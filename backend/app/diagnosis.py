"""Small multinomial Naive Bayes triage model. Scores are rankings, not probabilities."""
import math
import re
from collections import Counter

# Seed observations, discriminating checks and reversible recovery guidance.
PLAYBOOKS = {
    "Status mismatch": (
        "expected received 200 201 202 204 success response mismatch",
        "Compare the expected HTTP status with the endpoint contract and check whether the response is intentionally different.",
        "Correct the expected status if the endpoint is healthy. Avoid a code rollback based on a monitor mismatch alone."),
    "Server failure": (
        "500 501 502 503 504 505 507 server upstream gateway unavailable maintenance overload exception crash 5xx",
        "Compare application errors, upstream health and deployment timestamps against the last successful check.",
        "Restore the last healthy release only if its replacement reproduces the failure in staging."),
    "Access policy": (
        "401 403 407 unauthorized forbidden authentication permission denied token credentials",
        "Compare the monitor's access requirements with recent identity and policy changes.",
        "Restore the intended access policy and renew expired credentials through the secret manager."),
    "Route mismatch": (
        "301 302 307 308 400 404 405 410 422 redirect missing moved path route method",
        "Verify the configured path, method, expected status and ingress routes.",
        "Restore the previous route or update the monitor after confirming an intentional change."),
    "Capacity limit": (
        "429 quota throttled rate limit too many requests",
        "Compare request volume with the upstream rate limit and inspect Retry-After.",
        "Reduce polling frequency and add exponential backoff."),
    "Slow response": (
        "408 timeout timed out slow latency deadline readtimeout connecttimeout",
        "Compare response times with the monitor timeout and check slow downstream calls.",
        "Relieve the bottleneck before changing timeouts. Recheck latency under normal traffic."),
    "Connectivity": (
        "dns connecterror refused connection network tls ssl certificate handshake resolution unreachable",
        "Check public DNS, certificate expiry and reachability from the monitoring region.",
        "Restore the last known working DNS, certificate or network configuration."),
    "Dependency failure": (
        "dependency dependency downstream cascade upstream outage",
        "Trace the affected dependency first and check whether it failed before this service.",
        "Restore downstream health, then validate the caller and its retry policy."),
}


def tokens(text):
    return re.findall(r"[a-z]+|[0-9]+", text.lower())


def classify(observation, examples):
    counts = {name: Counter(tokens(seed[0])) for name, seed in PLAYBOOKS.items()}
    for label, evidence in examples:
        if label in counts:
            counts[label].update(tokens(evidence))
    vocab = set().union(*counts.values())
    features = [word for word in tokens(observation) if word in vocab]
    if not features:
        return "Insufficient evidence", "Collect the failing HTTP status and application logs.", "Verify the monitor settings before changing production."
    def score(label):
        row = counts[label]
        return sum(math.log((row[word]+1)/(sum(row.values())+len(vocab))) for word in features)
    winner = max(counts, key=score)
    return winner, *PLAYBOOKS[winner][1:]
