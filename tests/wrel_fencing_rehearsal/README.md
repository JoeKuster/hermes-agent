# WREL fencing rehearsal (native source, isolated)

Use an isolated checkout of this feature branch, not the installed gateway. From the repository root, using the existing supported Python and installed dependencies (psutil and jsonschema), run:

    python -E -s -B tests/wrel_fencing_rehearsal/verify.py

The runner checks 33 source hashes, copies only pinned files into a disposable directory, substitutes unrelated services, exercises the native SQLite implementation on disposable boards, and checks source integrity after testing. It never runs against a live Kanban database, starts a model, installs anything, modifies authorization, or activates a worker. Windows and Linux use the same command. Missing or different source bytes, failed tests or timeouts are a hold. Source drift requires review and a new pin set, not bypassing verification.

Expected: 7 valid operations; 21 rejected stale attempts with unchanged boards; independently alive old process rejected seven times after reclaim; valid successor completes; 100 two-process races with one winner each; 600 losing writes rejected; no SQLite busy or locked error. This is **source-level** qualification using substitutes, not a deployed Windows gateway test or release authorization. Verify installed source and runtime, actual role/profile configuration and rollback independently before a controlled canary. No new admission provider is required for this split patch; the existing admission/authorization controls remain unchanged.
