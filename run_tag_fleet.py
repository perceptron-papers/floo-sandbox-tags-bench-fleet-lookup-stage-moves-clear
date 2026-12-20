#!/usr/bin/env python3
"""Floo sandbox tags and names: fleet lookup with no machine attached.

Creates three small sandboxes (keep-warm 0) in floo-org with names and tags,
never runs a command in any of them, then:
  1. lists by a shared tag and by a tenant tag
  2. retags one sandbox (replace semantics) and lists old vs new tag
  3. clears tags on another and lists its old tag
  4. tries to create a fourth sandbox reusing a live name
  5. terminates all three and verifies the shared-tag list is empty
Records counts and walls for every step. No model calls, no execs.
"""
import json, os, subprocess, time

FLOO = os.path.expanduser("~/.local/bin/floo")
APP = os.environ.get("FLOO_APP", "burst-bench")
RUN = "pp1220"

def run(args):
    t0 = time.perf_counter()
    p = subprocess.run([FLOO, "--json", "--org", "floo-org"] + args,
                       capture_output=True, text=True, timeout=300)
    dt = round(time.perf_counter() - t0, 3)
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        data = {"raw_stdout": p.stdout[-800:], "raw_stderr": p.stderr[-800:]}
    return dt, p.returncode, data

def list_count(tag):
    wall, rc, data = run(["sandboxes", "list", "--app", APP, "--tag", tag])
    sbs = data.get("data", {}).get("sandboxes", [])
    return {"tag": tag, "wall_s": wall, "rc": rc, "count": len(sbs),
            "names": sorted(s.get("name") for s in sbs)}

def main():
    _, _, org = run(["orgs", "list"])
    current = [o for o in org["data"]["orgs"] if o["current"]][0]
    assert current["slug"] == "floo-org", f"active org is {current['slug']}, refusing"

    out = {"org": "floo-org", "app": APP, "execs_run": 0, "steps": {}}
    specs = [
        (f"{RUN}-alpha", ["task=tag-fleet-guide", "tenant=alpha", "stage=intake"]),
        (f"{RUN}-beta", ["task=tag-fleet-guide", "tenant=beta", "stage=intake"]),
        (f"{RUN}-gamma", ["task=tag-fleet-guide", "tenant=alpha", "stage=review"]),
    ]
    ids = {}
    try:
        for name, tags in specs:
            args = ["sandboxes", "create", "--app", APP, "--size", "small",
                    "--timeout", "900", "--keep-warm", "0", "--name", name]
            for t in tags:
                args += ["--tag", t]
            wall, rc, data = run(args)
            ids[name] = data["data"]["id"]
            out["steps"][f"create_{name}"] = {"wall_s": wall, "rc": rc}

        out["steps"]["list_shared"] = list_count("task=tag-fleet-guide")
        out["steps"]["list_tenant_alpha"] = list_count("tenant=alpha")
        out["steps"]["list_stage_intake"] = list_count("stage=intake")

        # retag beta: replace semantics, shared tag must be re-supplied
        wall, rc, data = run(["sandboxes", "tag", ids[f"{RUN}-beta"],
                              "task=tag-fleet-guide", "tenant=beta", "stage=done"])
        out["steps"]["retag_beta"] = {"wall_s": wall, "rc": rc}
        out["steps"]["list_stage_intake_after"] = list_count("stage=intake")
        out["steps"]["list_stage_done"] = list_count("stage=done")

        # clear gamma's tags entirely
        wall, rc, data = run(["sandboxes", "tag", "--clear", ids[f"{RUN}-gamma"]])
        out["steps"]["clear_gamma"] = {"wall_s": wall, "rc": rc}
        out["steps"]["list_shared_after_clear"] = list_count("task=tag-fleet-guide")
        out["steps"]["list_tenant_alpha_after_clear"] = list_count("tenant=alpha")

        # duplicate live name
        wall, rc, data = run(["sandboxes", "create", "--app", APP, "--size", "small",
                              "--timeout", "900", "--keep-warm", "0",
                              "--name", f"{RUN}-alpha", "--tag", "task=tag-fleet-guide"])
        err = data.get("error") if isinstance(data, dict) else None
        out["steps"]["duplicate_name"] = {
            "wall_s": wall, "rc": rc,
            "error": str(err)[:300] if err else None,
            "created_id": (data.get("data") or {}).get("id") if isinstance(data, dict) else None,
        }
        if out["steps"]["duplicate_name"]["created_id"]:
            ids["duplicate"] = out["steps"]["duplicate_name"]["created_id"]
    finally:
        for name, sb in ids.items():
            wall, rc, _ = run(["sandboxes", "terminate", "--yes-i-know-this-destroys-data", sb])
            out["steps"][f"terminate_{name}"] = {"wall_s": wall, "rc": rc}
    out["steps"]["final_list_shared"] = list_count("task=tag-fleet-guide")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.json")
    json.dump(out, open(path, "w"), indent=2)
    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    main()
