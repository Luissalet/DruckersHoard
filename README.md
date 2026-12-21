# Drucker's Hoard

[Leer en español](README.es.md)

Drucker's Hoard keeps one file per professional engagement and helps you compare scope changes, draft proposals, review deliverables and assemble delivery packages.

Contacts stay in People, payments in Ledger and source files in Atlas. The engagement file can hold references (`{app, id}`, a path or a URL), while a delivery ZIP contains the selected local files. A payment entered without a Ledger reference is marked `manual`.

## Run

Python 3.11 or later. For the tests, install `".[dev]"`.

Windows:

```powershell
git clone https://github.com/Luissalet/DruckersHoard.git
cd DruckersHoard
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m drucker   # http://127.0.0.1:5246
```

Linux and macOS:

```sh
git clone https://github.com/Luissalet/DruckersHoard.git
cd DruckersHoard
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m drucker   # http://127.0.0.1:5246
```

`--port` changes the port. `--data-dir` overrides `DRUCKER_DATA`. The default data folder is `data/` in the repository and is ignored by Git. It holds `drucker.db` (SQLite), the app's `mcp-token`, `packages/` and `proposals/`.

## What it does

| Page | Job |
| --- | --- |
| Engagements | Starts with what needs attention in every open engagement: overdue and near dates, versions to review, changes requested, results to send back, proofs that changed, open questions and payments, each one click from the exact item. Search by name or client and filter by status. Each file opens on its deliverables. Split the work into several at once, each with its due date and acceptance criteria. Tabs: Deliverables, Scope, Milestones, Questions, Decisions, Materials, Payments, Real hours, Assumptions, Change orders, References, History. The history lists recorded changes. Edits to engagement fields and items include old and new values in the history API. |
| Compare scope | Compare the initial request, agreement and new request (text or items). In `delta` mode, enter only the changes. In `full` mode, enter the whole scope to identify removals. Each item is added, removed, ambiguous, already included or unchanged. The comparison explains any estimated effort and offers choices for changes. Choose an engagement to record the decision. You can suggest bands from real hours and edit synonyms. |
| Proposal | Draft in Markdown, HTML or DOCX, with an optional template by engagement type. Every sentence is tagged verified (with its source fact), assumption or question. Export is refused while the text contains a deny-listed internal name. |
| Review | Compares what was requested with each version received, criterion by criterion. Accept a version or ask for changes with a note. Deliverable versions with file references (path, URL, Atlas file or family address) and optional SHA-256. A local file is hashed if it exists. Comments attach to a version and optionally to a page, region, time range or object. Comments can be open, fixed in a later version or marked won't fix. One version can be marked for delivery. Open comments become stale when there is a later version with a different hash or either hash is unknown. |
| Package | Verify without creating a package. Checks cover local files, any expected hashes, recognised file formats, declared source authorisations, instructions and limitations. A successful build writes `manifest.json` and `package.zip` for that package ID and offers the ZIP for download. Each successful build keeps its own download. |

The list of engagements stays on the left with its search, and the details of the open one on the right. Each deliverable can carry its hours: the engagement adds up what is left. UI text is in Spanish (Spain) and English (switch in the header; the choice is remembered).

## Questions from other apps

- **Is it already agreed?** An email, a note or a message from any app is compared with the scope of the engagement it belongs to. The answer is yes, no or partly, with what falls outside and its hours (`drucker_scope_check`). When no open engagement is about it, it says so.
- An engagement is handed to other apps as tasks with dates and hours (`task/json`), so a planner can say whether the dates hold. It also comes as a Markdown report and as a Word proposal.
- Any file of the family can be added as a version of a deliverable, and a web address as material of the engagement.

Engagements and deliverables can be looked at by selecting them and pressing Space. Ctrl K searches and offers what can be done with the selection.

## Changes proposed by an agent

An agent can propose changes to the details, the scope or the deliverables of an engagement without touching them. They are shown in place, and you keep some, discard others or undo the ones you kept. If the value has changed in the meantime, the proposal says so.

## Work that starts from a decision

A decision sent by Coase's Hoard arrives as an engagement with its first deliverable, due date, acceptance criteria and the exact proofs it cites. **What it rests on** opens the decision and each proof in the app that owns it. **Check they still hold** asks those apps whether the quoted text is still current. A corrected source shows its present text and marks the work as outdated until you accept the new text. The text first cited is kept. A stopped app leaves the last known state.

Documents sent later become new versions of the deliverable and can add criteria. After you review a version, **Send reviewed result back** returns it to the original decision with its document, the criteria met, the note and any proof that changed. Repeating a delivery recovers the same one. Due dates also appear in the family calendar.

## Real hours, live references, decisions

- **Bands from real hours.** By default, `GET /api/bands/suggest` and `drucker_bands_suggest` use `effort` items from closed engagements to propose hours per unit for each band part. They use the 10th to 90th percentile with three or more samples, and the observed minimum and maximum with fewer. Results include mean, standard deviation, min, max and `ok`, `scattered` (standard deviation above 60% of the mean) or `insufficient` (below the sample threshold). “Apply the reliable proposals” saves the changed bands with enough samples, including those marked `scattered`, through `PUT /api/settings`.
- **Live references.** `GET /api/engagements/{id}/refs` and `drucker_refs_resolve` ask People (`get_person`) for the current name, Ledger (`list_entries` / `search_entries`) for the amount and Atlas (`atlas_file_resolve`) for the file path. They report the match with the stored label or amount when available. They do not update the engagement. A lookup can return `unavailable` when the Hub or owner app is down. Set `HOARD_HUB_URL` to use a different Hub URL.
- **Atlas pointers in packages.** An export or editable file may be `atlas:<id>` or `{atlas, path}`. When Atlas resolves the pointer, Drucker uses the current path and compares the bytes with the SHA-256 when Atlas provides one. If Atlas is unavailable, an existing local fallback path can be used and the pointer is marked unverified.
- **More formats.** DOCX, XLSX, SVG and MP4/M4V are validated structurally (OOXML parts and relationships, sheets, viewBox and shapes, moov / media tracks / mdat). For PDF the checks cover the header, end marker, cross-reference table or stream and root reference, plus catalogue and page markers for files without object streams. GLB checks cover chunks, accessors and buffer ranges. Once the structural check passes, Drucker asks Vulcan for Khronos validation via `gltf_validate`. Reported validation errors fail the package and warnings alone pass. If Vulcan or the validator is unavailable, the check times out or Vulcan reports an incomplete run, Drucker keeps the structural result and notes that Khronos validation was unavailable. Other call failures fail the package.
- **Templates and DOCX.** An engagement has a type (`general`, `report`, `data`, `design`, `training`). The proposal adds the standing method, terms and questions of that type as `assumption` or `question`. `general` adds no template text. The JSON draft includes any deny-list violations. `format: docx` writes `proposal.docx` or `propuesta.docx` (deterministic bytes) under `proposals/<engagement-id>/<sha256>/` in the configured data folder when the deny-list check passes.
- **Synonyms.** Groups such as `informe = reporte` can be shared (`drucker_settings` with `synonyms`) or per engagement (`drucker_synonyms`, `PUT /api/engagements/{id}/synonyms`). Matches made through a synonym are marked `via_synonyms`.
- **Affected deliverables.** In Compare scope, expand Affected deliverables for an estimated change and select the versions to review. Including a request or accepting a change order opens one comment per selected version. Change orders links the decision, original version and latest version. A new version still needs review. In Review, mark a comment fixed in a specific later version or choose not to fix it. For API and MCP, pass the selected `review_targets[].version_id` values from the change order report as `affected_versions` when deciding. A stale selection cancels the entire operation. Refresh versions and select any replacement explicitly.
- **Decisions and change orders.** `drucker_scope_decide` and `POST /api/engagements/{id}/decide` record `include`, `change_order`, `defer` or `specify`. A change order requires an hours range. Money is optional. Include and change order add a new agreed scope item when the title is new, unless `add_to_scope` is `false`. `drucker_change_orders` and `GET /api/engagements/{id}/change-orders` (`.md` for Markdown) report current change orders, totals and budget. Only the latest decision for each request counts in the report.

## Scope comparison, in short

Matching uses accent-folded tokens with light stemming, Jaccard overlap and difflib sequence ratio. Changes in numbers or negation can make a similar item `ambiguous`.

Effort comes from editable rule bands and from which deliverables and milestones an item touches:

- `format`: output format of existing deliverables. Last stage only. Default 1-4 h per deliverable.
- `pipeline`: changes how the work is produced. Earlier stage, so everything after it is redone. Default 16-40 h plus 4-10 h for each extra deliverable or open milestone.
- `quantity` applies to a change in count. The default is 1–3 h per unit of difference before the ambiguity adjustment.
- `content` applies to an overlap with an agreed item that asks for more. The default is 4–12 h plus 2–4 h per affected deliverable. For any ambiguous estimate from the bands, the lower bound is set to zero.
- `given`: the hours you supply on the item (`{text, hours}` with a number, `[min,max]` or `{min,max}`) are used as given.

Added work without comparable scope, a recognised format or pipeline change, or supplied hours is `unestimated`. It is counted separately and excluded from the hours total. Choose `specify` to define and estimate it separately, or `defer`. Estimated changes offer `include`, `change_order` and `defer`.

### Language

Each `drucker_*` tool accepts `lang` (`es` or `en`). The proposal route also takes `lang`, and the UI sends `X-Lang` with its API requests. The server defaults to English for its messages and Spanish for proposals. Codes, numbers and text from engagement records stay as entered. History lines stored as message keys are translated on read.

A comparison explains how each item was classified and why an estimate applies. Monetary estimates require an hourly-rate range.

Saved bands: Compare scope > Effort bands edits every [min, max] pair and saves it for all engagements (`GET`/`PUT /api/settings` with `bands`, MCP `drucker_settings`). Only the parts you change are stored; "Back to defaults" (`bands: {}`) clears them. A call's own `bands` still override the saved ones part by part, and every comparison returns the `bands` it used.

## Surfaces

`faustus-plugin.json` declares the `production-order` to `production-brief` handoff. To check a brief, reread the engagement by ID and compare the scope, assumptions and source references with the request.

The `drucker_engagement_save` schema lists the fields for each item kind. A new scope item needs `title` and a new assumption needs `text`.

- REST uses `/api/...`. Browse the API at `/docs` or read `/openapi.json`. The API refuses modifying requests whose browser `Origin` host differs from the request `Host`. Create a proposal draft with `POST /api/engagements/{id}/proposal`, download Markdown, HTML or DOCX at `GET /api/engagements/{id}/proposal.{ext}` and download a built package at `GET /api/packages/{id}/zip`.
- MCP (stdio). Run `python -m drucker.mcp_server` with the same virtual environment. The bridge can list Drucker tools before the app starts. Calls go to `POST /api/agent/call` with the app bearer token. Set `DRUCKER_URL` for a different local HTTP port and `DRUCKER_TOKEN_FILE` for a different token path. The default URL is `http://127.0.0.1:5246` and the default token file is `mcp-token` in the data folder selected by `DRUCKER_DATA` or the repository default. If the app starts with `--data-dir`, point the bridge to the same folder. `GET /api/agent/tools` lists the app tools over HTTP.

  Drucker tools. `drucker_engagements`, `drucker_engagement_get`, `drucker_engagement_save`, `drucker_item_save`, `drucker_item_delete`, `drucker_history`, `drucker_scope_compare`, `drucker_proposal`, `drucker_review`, `drucker_deliverable_save`, `drucker_version_add`, `drucker_comment_add`, `drucker_comment_status`, `drucker_deliver_select`, `drucker_package_verify`, `drucker_package`, `drucker_settings`, `drucker_example`, `drucker_bands_suggest`, `drucker_refs_resolve`, `drucker_synonyms`, `drucker_proposal_templates`, `drucker_scope_decide`, `drucker_change_orders`, `drucker_scope_check`. Proposals use `proposal_list`, `proposal_get`, `proposal_ready`, `proposal_decide` and `proposal_undo`. Read-only tools declare `readOnlyHint`. `drucker_item_delete` declares `destructiveHint`. `drucker_proposal` writes a file for `docx`.
- Open by address. Engagements, deliverables, items and saved versions have family addresses. The workbench opens the addressed view and highlights the record. Eligible deliverables can show related results from central memory below the review, using the saved title.
- The common Copilot panel and launcher use `/api/copilot/*`. `window.hoardCopilot` reports the current page, tab, engagement and deliverable when available. `/api/copilot/info` returns local metadata and the last discovered destination; the launcher checks the destination when the panel opens. `DRUCKER_FAUSTUS_URL` or the shared `HOARD_FAUSTUS_URL` can override the relay URL.

## Data

SQLite tables: `engagements`, `items` (scope, milestone, material, decision, payment, assumption, question, effort), `history`, `deliverables`, `versions`, `comments`, `packages`, `settings`. Example data is invented and marked as such («Cooperativa Ejemplo S. L. (ficticia)»); load it from the Engagements page.

## Tests

```
.venv/Scripts/python -m pytest -q
```

Tests use temporary data folders, simulated replies from other apps and generated sample files.

## Limits

- Hours are estimated using rules or supplied by the caller. Comparisons run without a model.
- A package needs local files. For an Atlas pointer, a live revision can be checked when Atlas supplies a hash. Use a recorded local fallback if Atlas is unavailable.
- Structural format checks cover ZIP, JSON, CSV, PDF, PNG, GLB, STL, DOCX, XLSX, SVG and MP4/M4V. Other extensions may be included without a format check. Khronos validation of a GLB requires Vulcan.
- Live lookups need the Hub and owner app. Drucker searches Ledger by date window or title and matches the stored entry ID against the results.
- The UI is served on `127.0.0.1` without sign-in. Agent calls use the app bearer token.

## Skills for the agents that connect

The `skills` block of `faustus-plugin.json` requests `engagement-proposal-and-delivery`, `writing-plans`, `pretask-interview`, `docs-release-review` and `studio-drucker-engagement-brief`. When the MCP bridge has a populated local skills shelf, it names available skills on connection, offers them as prompts and exposes `skills_list`, `skill_read`, `skills_library` and `skills_assign`. Manage the selection from the Hub’s Skills tab. Use `DRUCKER_DATA_DIR` if the bridge must look for its skills shelf in a different directory. Set `HOARD_SKILLS=0` to disable the skills feature.

## Central memory

The manifest's `x-knowledge` block declares central-memory writes (none) and events available for indexing (none). Its read-only catalog can read `deliverables`, `engagements`, `items`, `versions`.

The read-only `drucker_link_health` tool takes no arguments. It returns the app ID and version through the authenticated HTTP tool call without reading engagement records.
