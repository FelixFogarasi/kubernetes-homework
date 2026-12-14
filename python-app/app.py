import concurrent.futures
import logging
import os
import socket
import time
from flask import Flask, jsonify, request
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
APP_VERSION = "2.0"


def compute_primes(duration_seconds: float) -> tuple[int, float]:
    """Prímszámokat keres a megadott ideig CPU-terhelés generálásához."""
    start_time = time.time()
    end_time = start_time + duration_seconds
    count = 0
    num = 2

    while time.time() < end_time:
        is_prime = True
        limit = int(num**0.5) + 1
        for i in range(2, limit):
            if num % i == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
        num += 1

    elapsed = round(time.time() - start_time, 2)
    return count, elapsed


@app.route("/api/message")
def api_message():
    return jsonify({
        "message": "Hello from Python v2.0!",
        "application": "Kubernetes homework",
    })


@app.route("/api/info")
def api_info():
    return jsonify({
        "hostname": socket.gethostname(),
        "version": APP_VERSION,
    })


@app.route("/api/compute")
def api_compute():
    try:
        seconds = float(request.args.get("seconds", 5))
    except ValueError:
        seconds = 5.0

    # Max 15 másodperces korlát a kiírás szerint
    seconds = max(0.1, min(seconds, 15.0))
    primes_found, elapsed = compute_primes(seconds)

    return jsonify({
        "hostname": socket.gethostname(),
        "execution_time": elapsed,
        "calculation": "prime numbers",
        "result": primes_found,
    })


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


def send_single_request(url: str, duration: float, req_id: int) -> None:
    try:
        resp = requests.get(
            f"{url.rstrip('/')}/api/compute",
            params={"seconds": duration},
            timeout=duration + 10,
        )
        logger.info(
            "Req #%d -> HTTP %d | %s",
            req_id,
            resp.status_code,
            resp.text.strip(),
        )
    except Exception as exc:
        logger.error("Req #%d failed: %s", req_id, exc)


def run_load_generator() -> None:
    backend_url = os.getenv("BACKEND_URL", "http://python-backend:5001")
    request_interval = float(os.getenv("REQUEST_INTERVAL", "1"))
    compute_duration = float(os.getenv("COMPUTE_DURATION", "5"))
    concurrent_requests = int(os.getenv("CONCURRENT_REQUESTS", "3"))

    logger.info(
        "Starting load-generator | BACKEND_URL=%s | INTERVAL=%ss | DURATION=%ss | CONCURRENT=%d",
        backend_url,
        request_interval,
        compute_duration,
        concurrent_requests,
    )

    batch = 0
    while True:
        batch += 1
        logger.info("--- Starting batch #%d ---", batch)
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=concurrent_requests
        ) as executor:
            futures = [
                executor.submit(
                    send_single_request, backend_url, compute_duration, i + 1
                )
                for i in range(concurrent_requests)
            ]
            concurrent.futures.wait(futures)

        time.sleep(request_interval)


if __name__ == "__main__":
    mode = os.getenv("APP_MODE", "server").strip().lower()
    if mode == "load-generator":
        run_load_generator()
    elif mode == "server":
        app.run(host="0.0.0.0", port=5000, threaded=True)
    else:
        raise ValueError(f"Unsupported APP_MODE: {mode}")
