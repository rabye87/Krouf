"""Queue jobs on the RunPod Serverless GPU endpoint (api.runpod.ai) and ask whether one is still running."""
import logging
import time

import requests

log = logging.getLogger(__name__)

API = "https://api.runpod.ai/v2"
ACTIVE = {"IN_QUEUE", "IN_PROGRESS"}


class RunPodError(RuntimeError):
    pass


class RunPod:
    def __init__(self, api_key, endpoint_id, session=None, timeout=30):
        if not api_key or not endpoint_id:
            raise ValueError("missing RunPod API key or endpoint id")
        self.endpoint_id = endpoint_id
        self.http = session or requests.Session()
        self.http.headers.update({"Authorization": f"Bearer {api_key}"})
        self.timeout = timeout

    def _call(self, method, path, **kw):
        r = self.http.request(method, f"{API}/{self.endpoint_id}/{path}", timeout=self.timeout, **kw)
        if r.status_code >= 400:
            raise RunPodError(f"{method} {path}: HTTP {r.status_code} {r.text[:300]}")
        return r.json()

    def start(self, job):
        """Queue `job` (the input dict); returns the RunPod job id."""
        return self._call("POST", "run", json={"input": job})["id"]

    def status(self, job_id):
        return self._call("GET", f"status/{job_id}")

    def active(self, job_id):
        return self.status(job_id).get("status") in ACTIVE

    def wait(self, job_id, timeout=1800, every=5):
        """Poll until the job ends; returns the final status dict."""
        end = time.time() + timeout
        while True:
            st = self.status(job_id)
            if st.get("status") not in ACTIVE:
                return st
            if time.time() > end:
                raise RunPodError(f"job {job_id} still {st.get('status')} after {timeout} s")
            time.sleep(every)
