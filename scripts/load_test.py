"""Send many Ask questions at once to a running demo backend and print latency and outcomes.

Start the scripted backend first (no key, no cost), then run this in a second terminal:

    DEMO_PORT=8010 DEMO_MODEL_DELAY=0.5 python scripts/demo_backend.py
    python scripts/load_test.py --levels 1,4,8,16 --rounds 3

It signs in as the synthetic test patient, uploads the synthetic Patient 1 PDF, confirms it, then
for each level sends that many questions at the same moment, `--rounds` times. It prints counts
and times only, never question or answer text. For local use against the demo backend only.
"""

import argparse
import math
import sys
import threading
import time
from pathlib import Path

import httpx

PDF = Path(__file__).resolve().parent.parent / "data/synthetic/patient1_discharge_summary.pdf"
QUESTION = "What dose of furosemide is listed?"
# Not 8000, where the real backend (with the real, paid model) usually runs.
DEFAULT_BASE_URL = "http://127.0.0.1:8010"
DEMO_MARKER = "/demo-backend"  # served only by scripts/demo_backend.py


def nearest_rank(values: list[float], percentile: int) -> float:
    ordered = sorted(values)
    return ordered[max(1, math.ceil(percentile / 100 * len(ordered))) - 1]


def prepare(client: httpx.Client) -> str:
    """Sign in, upload and confirm Patient 1's papers. Returns the patient ID.

    Stops first unless the server is the scripted demo backend: against the real backend this
    would make real model calls (cost) and write into its database."""
    try:
        is_demo = client.get(DEMO_MARKER).status_code == 200
    except httpx.HTTPError:
        is_demo = False
    if not is_demo:
        raise SystemExit(
            "This is not the scripted demo backend. Start it with "
            "DEMO_PORT=8010 python scripts/demo_backend.py and try again."
        )
    signed_in = client.post("/auth/dev-login", data={"persona": "alex"})  # 303 to the UI
    if signed_in.status_code >= 400:
        raise SystemExit("Test sign-in failed: is DEV_LOGIN on and the demo backend running?")
    patient_id = client.get("/me").json()["patients"][0]["id"]
    with PDF.open("rb") as pdf:
        upload = client.post(
            "/documents",
            data={"patient_id": patient_id},
            files={"file": (PDF.name, pdf, "application/pdf")},
        )
    upload.raise_for_status()
    job_id = upload.json()["job_id"]
    for _ in range(120):
        status = client.get(f"/jobs/{job_id}").json()["status"]
        if status in ("SUCCEEDED", "FAILED"):
            break
        time.sleep(0.5)
    if status != "SUCCEEDED":
        raise SystemExit(f"The upload job did not succeed (last status: {status}).")
    extraction = client.get(f"/patients/{patient_id}/extraction").json()
    decisions = {
        "version_id": extraction["version_id"],
        "items": [{"id": item["id"], "action": "confirm"} for item in extraction["items"]],
    }
    client.put(f"/patients/{patient_id}/profile", json=decisions).raise_for_status()
    return patient_id


def one_round(base_url: str, cookies: httpx.Cookies, patient_id: str, level: int) -> list:
    """`level` questions released at the same moment: [(status, seconds), ...]."""
    results: list[tuple[int, float]] = []
    lock = threading.Lock()
    start = threading.Barrier(level, timeout=60)

    def ask() -> None:
        with httpx.Client(base_url=base_url, cookies=cookies, timeout=120) as client:
            start.wait()
            began = time.monotonic()
            try:
                status = client.post(
                    f"/patients/{patient_id}/ask", json={"question": QUESTION}
                ).status_code
            except httpx.HTTPError:
                status = 0
            with lock:
                results.append((status, time.monotonic() - began))

    threads = [threading.Thread(target=ask) for _ in range(level)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--levels", default="1,4,8,16")
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args(argv)

    with httpx.Client(base_url=args.base_url, timeout=60) as client:
        patient_id = prepare(client)
        cookies = client.cookies

    sys.stdout.write("level  sent  200s  503 busy  other errors  p50 ms  p95 ms  requests/s\n")
    for level in (int(n) for n in args.levels.split(",")):
        results: list[tuple[int, float]] = []
        began = time.monotonic()
        for _ in range(args.rounds):
            results += one_round(args.base_url, cookies, patient_id, level)
        elapsed = time.monotonic() - began
        ok = sum(status == 200 for status, _ in results)
        busy = sum(status == 503 for status, _ in results)
        times = [seconds * 1000 for _, seconds in results]
        sys.stdout.write(
            f"{level:>5}  {len(results):>4}  {ok:>4}  {busy:>8}  {len(results) - ok - busy:>12}  "
            f"{nearest_rank(times, 50):>6.0f}  {nearest_rank(times, 95):>6.0f}  "
            f"{len(results) / elapsed:>10.2f}\n"
        )


if __name__ == "__main__":
    main()
