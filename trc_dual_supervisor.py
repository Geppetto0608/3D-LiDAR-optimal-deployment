"""Linux handoff for a running sequential TR-C campaign; frozen workers are unchanged."""
import argparse
from collections import deque
import csv
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time


def read(path):
    return json.loads(path.read_text())


def now():
    return datetime.now(timezone.utc).isoformat()


def cmdline(pid):
    return Path(f"/proc/{pid}/cmdline").read_bytes().decode().strip("\0").split("\0")


def proc_fields(pid):
    return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()


def sockets():
    groups = {}
    for cpu in sorted(os.sched_getaffinity(0)):
        info = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/physical_package_id")
        groups.setdefault(int(info.read_text()), []).append(cpu)
    if len(groups) < 2:
        raise RuntimeError("Two accessible physical CPU sockets required")
    return {i: groups[i] for i in sorted(groups)[:2]}


def main(root):
    root = root.resolve()
    source = root / "source"
    script = str(source / "trc_comparison.py")
    # The control program lives outside source/. Import the campaign's frozen protocol.
    sys.path.insert(0, str(source))
    import trc_comparison as study
    if Path(study.__file__).resolve() != Path(script):
        raise RuntimeError("Incorrect experiment module")
    lock = (root / "dual_supervisor.lock").open("a+")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    mpath = root / "manifest.json"
    m = read(mpath)
    if m["status"] != "running" or m["effective_execution"]["workers"] != 1:
        raise RuntimeError("Expected the original live sequential campaign")
    study.verify_inputs(root, m)
    spec, jobs = read(root / "spec.json"), read(root / "jobs.json")
    if jobs != study.jobs(spec):
        raise RuntimeError("Frozen schedule mismatch")
    cpus = sockets()
    env = study.worker_environment()
    old = m["supervisor_pid"]
    wanted = [script, "--orchestrate", "--output", str(root), "--execute"]
    pidfd = os.pidfd_open(old)
    if cmdline(old)[2:] != wanted or int((root / "supervisor.lock").read_text()) != old:
        raise RuntimeError("Cannot identify original supervisor")
    def send(sig):
        signal.pidfd_send_signal(pidfd, sig)
    def retire():
        # Default SIGTERM goes only to the suspended parent, never its process group.
        send(signal.SIGTERM)
        send(signal.SIGCONT)

    committed = False
    old_retired = False
    live = {}
    send(signal.SIGSTOP)
    try:
        for _ in range(200):
            if proc_fields(old)[0] == "T":
                break
            time.sleep(.01)
        else:
            raise RuntimeError("Original supervisor did not quiesce")
        original = mpath.read_bytes()
        m = json.loads(original)
        idx = len(m["completed"])
        ordered = [j["job_id"] for j in jobs]
        current = m["current_job"]
        if (m["status"] != "running" or m["supervisor_pid"] != old or
                [c["job_id"] for c in m["completed"]] != ordered[:idx] or current != ordered[idx]):
            raise RuntimeError("Not at an identifiable job boundary; retry")
        kids = Path(f"/proc/{old}/task/{old}/children").read_text().split()
        if len(kids) != 1:
            raise RuntimeError("Expected one live original worker; retry")
        child = int(kids[0])
        if cmdline(child)[2:] != [script, "--worker", current, "--output", str(root), "--execute"]:
            raise RuntimeError("Original worker command mismatch; retry")
        if {p.name for p in (root/"jobs").iterdir()} != set(ordered[:idx+1]):
            raise RuntimeError("Unexpected/missing job directories; refusing to overwrite")
        if not all((root/"jobs"/i/"result.json").is_file() for i in ordered[:idx]):
            raise RuntimeError("Missing result from sequential prefix")
        disk_floor = spec["comparison"]["min_free_disk_gib"]
        if study.core.available_ram() < 32 or shutil.disk_usage(root).free < disk_floor*2**30:
            raise RuntimeError("Insufficient resources for handoff")
        # The old worker retains its original affinity. Prefer the other socket for its peer.
        cpu = int(proc_fields(child)[36])  # field 39, processor
        slot = next((s for s in cpus if cpu in cpus[s]), min(cpus))
        began = datetime.fromisoformat(m["current_job_started_at"]).timestamp()
        live[slot] = dict(id=current, job=jobs[idx], pid=child, proc=None,
                          start=time.monotonic()-(time.time()-began),
                          at=m["current_job_started_at"], cohort="handoff_unpinned")
        pending = deque(jobs[idx+1:])
        done = {z["job_id"]: z for z in m["completed"]}
        backup = root/"manifest.before_two_workers.json"
        with backup.open("xb") as f:
            f.write(original)
        m.update(supervisor_pid=os.getpid(), execution_change=dict(at=now(),
            previous_supervisor=old, serial_prefix=idx, transition_job=current,
            source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            socket_cpus=cpus, timing_note="Do not pool serial, transition and paired-worker timings."))
        m["effective_execution"].update(workers=2, threads=spec["optimization"]["threads"])

        def state():
            m["active_jobs"] = {str(s): dict(job_id=v["id"], pid=v["pid"], started_at=v["at"],
                                            cohort=v["cohort"]) for s,v in sorted(live.items())}
            m["current_job"] = next((v["id"] for v in live.values()), None)
            m["current_job_started_at"] = next((v["at"] for v in live.values()), None)
            m["completed"] = [done[i] for i in ordered if i in done]
            study.save_state(mpath, m)

        state()
        committed = True
        print(f"{now()} HANDOFF {current} pid={child}; preserved {idx} completed jobs", flush=True)
        failure = None
        errors = {}
        while live or (pending and not failure):
            changed = False
            for s, v in list(live.items()):
                proc = v["proc"]
                # Keeping the original parent paused preserves the exit status of its
                # child in /proc until verified (this process cannot waitpid that child).
                if proc is None:
                    fields = proc_fields(v["pid"])
                    rc = os.waitstatus_to_exitcode(int(fields[49])) if fields[0] == "Z" else None
                else:
                    rc = proc.poll()
                if rc is None:
                    if time.monotonic()-v["start"] > spec["comparison"]["hard_job_seconds"]:
                        os.kill(v["pid"], signal.SIGKILL)
                    continue
                if proc is None:
                    retire()
                    old_retired = True
                del live[s]
                changed = True
                jid = v["id"]
                try:
                    if rc:
                        raise RuntimeError(f"exit={rc}")
                    r = read(root/"jobs"/jid/"result.json")
                    if r["status"] != "complete" or r["job"] != v["job"]:
                        raise RuntimeError("Missing or mismatched completion")
                    done[jid] = dict(job_id=jid, process_wall_sec=time.monotonic()-v["start"],
                                     started_at=v["at"], finished_at=now(),
                                     execution_cohort=v["cohort"], socket=s if proc else None)
                    print(f"{now()} DONE {jid} [{len(done)}/{len(jobs)}]", flush=True)
                except Exception as exc:
                    failure = f"{jid}: {exc!r}"
                    errors[jid] = failure
                    m.update(status="draining_after_error", errors=errors)
                    print(f"{now()} ERROR {failure}", flush=True)
            for s in cpus:
                if failure or not pending or s in live:
                    continue
                if shutil.disk_usage(root).free < disk_floor*2**30:
                    failure = "Insufficient output storage"
                    break
                if study.core.available_ram() < (32 if live else 12):
                    continue
                j = pending[0]
                jid = j["job_id"]
                if (root/"jobs"/jid).exists():
                    raise RuntimeError(f"Refusing duplicate {jid}")
                command = ["taskset", "-c", ",".join(map(str,cpus[s])), sys.executable, "-u",
                           script, "--worker", jid, "--output", str(root), "--execute"]
                with (root/"logs"/(jid+".log")).open("x") as log:
                    proc = subprocess.Popen(command, cwd=source, env=env, stdin=subprocess.DEVNULL,
                                            stdout=log, stderr=subprocess.STDOUT)
                pending.popleft()
                live[s] = dict(id=jid, job=j, pid=proc.pid, proc=proc, start=time.monotonic(),
                               at=now(), cohort="two_worker_protocol")
                print(f"{now()} START {jid} socket={s} pid={proc.pid}", flush=True)
                changed = True
            if changed:
                state()
            if live or (pending and not failure):
                time.sleep(.25)
        if failure:
            raise RuntimeError(failure)
        study.verify_inputs(root, m)
        if list(z["job_id"] for z in m["completed"]) != ordered:
            raise RuntimeError("Final inventory mismatch")
        with (root/"execution_cohorts.csv").open("x", newline="") as f:
            w = csv.writer(f)
            w.writerow(["job_id","execution_cohort","socket","started_at","finished_at"])
            for i in ordered:
                w.writerow([i,done[i].get("execution_cohort","serial"),done[i].get("socket"),
                            done[i].get("started_at"),done[i].get("finished_at")])
        m["status"] = "reporting"
        state()
        study.report(root)
        if m["validate_results"]:
            m["status"] = "validating"
            state()
            with (root/"logs/validation.log").open("x") as log:
                subprocess.run([sys.executable,"-u",str(source/"trc_validation.py"),"--root",str(root)],
                               env=env, cwd=source, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=86400)
        m.update(status="complete", finished_at=now())
        state()
        print(f"{now()} COMPLETE jobs={len(done)}", flush=True)
    except BaseException as exc:
        if committed:
            m.update(status="failed", error=repr(exc), finished_at=now())
            state()
        raise
    finally:
        if not committed:
            send(signal.SIGCONT)
        elif not old_retired:
            # Never let a stale parent race the new owner after committing the handoff.
            retire()
        os.close(pidfd)
        lock.close()


def detach(root):
    """Archive only the new control program; neither worker nor input hashes change."""
    root = root.resolve()
    if read(root/"manifest.json")["status"] != "running":
        raise RuntimeError("No running campaign to hand off")
    control = root / "control_two_workers"
    control.mkdir(exist_ok=False)
    script = control / Path(__file__).name
    shutil.copyfile(__file__, script)
    command = [sys.executable, "-u", str(script), "--root", str(root), "--execute"]
    with (root/"launcher.log").open("a") as log:
        proc = subprocess.Popen(command, cwd=control, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                                OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
                                CUDA_VISIBLE_DEVICES=""), stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (control/"launch.json").write_text(json.dumps(dict(at=now(), pid=proc.pid, command=command,
        sha256=hashlib.sha256(script.read_bytes()).hexdigest()), indent=2)+"\n")
    print(f"Detached handoff controller PID {proc.pid}; confirm effective_execution and active_jobs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("--detach", action="store_true")
    args = parser.parse_args()
    (detach if args.detach else main)(args.root)
