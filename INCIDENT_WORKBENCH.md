# Incident workbench

[Watch the one-minute replay](https://marellavenkatadeepak.github.io/marella-portfolio/cloudpulse.mp4) · [Inspect the public checkout change](https://github.com/marellavenkatadeepak/cloudpulse-sre-demo/commit/84cb9331)

### Walkthrough transcript

| Time | What to look for |
| --- | --- |
| 00:00 | One service is down. Open the incident workbench from the monitoring dashboard. |
| 00:06 | The dashboard uses demonstration data. The replay draws on a real change in a public test repository. |
| 00:12 | Storefront calls Checkout. A checkout failure can affect customers even when Storefront is up. |
| 00:18 | Choose **Replay sample outage** for a separate read-only example. |
| 00:24 | A 200 response is followed by two 503s. An HTTP responder was reachable, ruling out complete loss of connectivity to that responder. |
| 00:30 | Commit 84cb9331 landed at 17:47:18 UTC, shortly before the simulated 17:49 failure. Check deployment records before assigning cause. |
| 00:36 | CodeLens flags the added 503 response and a TODO. The status change directly matches the observed symptom. |
| 00:42 | Inspect the inverse diff. It would restore HTTP 200. No rollback is performed. |
| 00:48 | Reproduce both revisions in staging and verify recovery with two fresh checks of the service and callers. |
| 00:54 | Export the incident report and draft runbook for review. |

The silent video shows the local frontend with synthetic dashboard and dependency data. The example report came from the project's sample handler using GitHub history and a live CodeLens request. The recording replays that captured response for repeatability. No production traffic or credentials appear.

### Run the sample yourself

Sign in, expand Incident workbench, then choose Replay sample outage. The replay uses synthetic checks, the public cloudpulse-sre-demo repository and a live CodeLens review. It links to a pre-created draft. It does not write any data.

## Investigate a real monitor

1. Select the service. Map the services it calls and optionally set a public GitHub owner/repository and relative service path. Save the mapping.
2. Choose Investigate for a recent incident. The graph shows immediate links. Impact analysis follows transitive callers and checks nearby downstream incidents.
3. Compare the checks, GitHub timeline and CodeLens findings. The hypothesis comes from an in-process multinomial Naive Bayes classifier trained on small seed examples and up to 100 approved cases per monitor. Reports and response plans are assembled from evidence and class-specific guidance. No hosted LLM is required. This tool cannot tell which revision was deployed.
4. Edit and approve the runbook. Reopen it from Reports & runbooks. Reinvestigation refreshes evidence and preserves approved steps. Monitor deletion removes its workbooks and mappings.
5. Review rollback shows the inverse of the latest candidate change. Only approve after checking deployment history. A fine-grained, short-lived GitHub token needs Contents and Pull requests write permissions on the selected repository. Browser requests go directly to GitHub. No token is stored by the application. A new branch and draft PR may trigger existing workflows. No automatic merge or production rollout occurs.

## Constraints

CloudPulse looks up five matching commits from the previous 24 hours on the default branch and sends up to eight public text patches from the newest change to CodeLens. The review scans added lines, excluding syntax checks that need complete source. GitHub unauthenticated read quotas and serverless timeouts can interrupt this step. Gaps appear in the report. Saved workbooks include public patch excerpts. Branch creation requires the exact default-branch tip, a single parent, complete modified text files in scope and no .github changes. Check the final GitHub diff again before merging. This integration does not require an AI provider key, paid API, external queue or new database service.
