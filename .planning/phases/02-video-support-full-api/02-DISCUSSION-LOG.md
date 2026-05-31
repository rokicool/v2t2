# Phase 2: Video Support & Full API - Discussion Log

**Created:** 2026-05-30
**Status:** Decisions recorded

## Decision Audit Trail

### Video File Handling
- **Q:** Should video files have a separate endpoint or field in POST /jobs?
- **A:** No. The ffmpeg preprocessing pipeline already handles both audio and video uniformly (D-08 uses `-vn` to strip video). Adding a separate endpoint or `media_type` field would create unnecessary API surface without providing value. The pipeline is format-agnostic — just expand the accepted extensions list.

### Result Storage Format
- **Q:** Store `result.txt` and `result.json` separately, or derive text from JSON on the fly?
- **A:** Store `result.json` as the canonical result, derive `result.txt` on-the-fly for `format=text` queries. Single source of truth per D-32. The text derivation is trivial (join segment texts), so storage duplication isn't worth the consistency risk.

### Word-Level Timestamps
- **Q:** Enable `word_timestamps=True` by default? Performance concern?
- **A:** Yes, enable by default. faster-whisper's `word_timestamps=True` adds negligible overhead (confirmed: it's a minor post-processing pass on already-computed cross-attention weights). The benefit for downstream consumers (subtitle generation, search, diarization prep) outweighs the cost.

### Job Statistics Collection
- **Q:** Maintain in-memory counters or scan job directories on each health request?
- **A:** Scan job directories on each health request via `JobStore.get_stats()`. For v1 scale (<1000 jobs), directory scanning is fast (<1ms). In-memory counters would require synchronization across the job manager and store, creating complexity that's not justified at this scale.

### Worker Return Type
- **Q:** Use a Pydantic model, TypedDict, or dataclass for `TranscribeResult`?
- **A:** Let the agent decide based on codebase conventions. The `models/` package uses Pydantic models, so a Pydantic model is consistent. However, a simple dataclass avoids the import overhead for what is essentially an internal transfer object.

### Health Stats Field Name
- **Q:** `job_stats` or `statistics` or `jobs` in the health response?
- **A:** `job_stats` — specific enough to distinguish from future server-level statistics (memory, CPU, disk) while staying concise.

---

*Discussion log for: Phase 2-Video Support & Full API*
*Last updated: 2026-05-30*
