# MangaUpdates API research

Verified 2026-12-03 against the [official API documentation](https://mangaupdates.apidocumentation.com/) and `https://api.mangaupdates.com/v1`. Used the supplied embedded OpenAPI extraction `/tmp/mu-spec.json` (SHA-256 `b60891c85e5b707ccee5f42e108d992ef62257fa2acef30a7eae27fb3a031b88`) and `/tmp/mu-docs.js`. Requests were sequential, with at least two seconds between API requests, without credentials or cookies. Only GETs and documented read-only POST searches were used. Counts below are observations, not stable fixtures.

## Native genres and categories

**Documented:** `POST /series/search` accepts string arrays `genre`, `exclude_genre`, and `category`. The spec does not describe Boolean semantics or expose a separate `exclude_category` property.

**Observed:** included genres act as AND; excluded genres remove matches containing any excluded genre. With `perpage: 5`:

| Request fields | Observation |
| --- | --- |
| `genre: ["Action", "Romance"], exclude_genre: ["Comedy"]` | 2,502 hits; all five returned records had both included genres and lacked Comedy. |
| Same inclusions, `exclude_genre: ["Comedy", "Drama"]` | 1,059 hits; all five had both included genres and neither exclusion. |
| `search: "Naruto", genre: ["Action", "Romance"]` | 7 hits; the main Naruto record (Action, without Romance) was absent from the first page. |

**Observed:** category inclusions also act as AND; a leading ASCII `-` supplies native exclusion inside the same array:

| `category` | `total_hits` |
| --- | ---: |
| `["Strong Female Lead"]` | 3,945 |
| `["Strong Female Lead", "Reincarnation"]` | 272 |
| `["Strong Female Lead", "-Reincarnation"]` | 3,673 |
| `["Strong Female Lead", "-Strong Female Lead"]` | 0 |

The two disjoint counts sum to the inclusion-only count. Detail checks confirmed that series `7062334748` from the intersection has both tags, while `45534909082` from the exclusion result has Strong Female Lead without Reincarnation. This syntax works upstream; client-side filtering and full-catalog scans are unnecessary for these combinations. Unknown: escaping category names beginning with `-`, nonexistent-tag behavior, and whether every edge case follows these semantics.

`GET /genres` returned 36 genre records anonymously, with names, descriptions, demographic flags, and statistics. Category lookup has `POST /categories/findByExact` and `/categories/findByPrefix` with `{ "category": "..." }` (documented, not live-tested here). `/categories/search` is broad matching: searching Strong Female Lead returned 805 hits, including other categories; do not treat it as exact lookup.

## Page sizes

The OpenAPI specifies integer `perpage` without enum, minimum, or maximum. Response metadata is named `per_page`.

| Endpoint / probe | Requested `perpage` | Observed `per_page` |
| --- | --- | --- |
| `/series/search`, `search: "Naruto"` | 5, 10, 15, 25, 50, 100 | Each accepted exactly; result counts matched. |
| Same search | 2, 20 | Both silently became 25, HTTP 200. |
| `/categories/search`, `search: "Strong Female Lead"` | 5 | 40, with 40 records. |
| `/releases/search`, numeric series search | 5 | 5. |
| `/reviews/search`, Naruto `series_id` | 5 | 5 (only three matching reviews). |

These are verified sizes, **not an exhaustive whitelist or maximum**. Other endpoints and sizes remain unverified. Preserve upstream page metadata; do not claim a requested size was honored when it was normalized. A smaller output limit requires deliberate client-side slicing with honest pagination semantics.

## Publication completion versus scanlation completion

**Documented:** series search has `filter` and its replacement `filters` array, with `completed`, `scanlated`, `oneshots`, `no_oneshots`, `some_releases`, and `no_releases`. The spec lists values without defining them. Series detail exposes free-text `status` and Boolean `completed`.

**Observed distinction:** `filters: ["completed"]` returned series `29529374225` (`!`), `1533629532` (`!Gangan Yarouze!`), and `35857482574` (`!Khchange!`); each detail record had `status: "1 Volume (Complete)"` but **`completed: false`**. Therefore the search filter and detail Boolean are not interchangeable.

`filters: ["scanlated"]` returned series `40653066738` and `77452739123`; both inspected detail records had `completed: true`. All these search probes used `perpage: 5`.

The [official Naruto page](https://www.mangaupdates.com/series/7z3yqqk/naruto) labels `info-box-status` as “Status in Country of Origin” and `info-box-completed` as “Completely Scanlated?”. Its API detail has `completed: true`. The [official status FAQ](https://api.mangaupdates.com/v1/faq/7/questions/51) describes the status field in terms of volumes published in the country of origin. The site labeling and live evidence identify detail `completed` as scanlation completion; the publication meaning of search `completed` is inferred from the matching status records. Preserve the raw status text; do not rename the Boolean to publication-completed or derive a reliable publication enum from arbitrary text without a separate policy. Treatment of cancelled/hiatus records and filter combinations remains unverified.

## Alternate and non-Latin titles

**Documented:** details provide `associated[].title`; search results provide `hit_title` separately from `record.title`.

**Observed:** `/series/search` with `perpage: 5` and each of `Naluto`, `ナルト`, `火影忍者`, and `Наруто` ranked canonical Naruto (`series_id: 17360452316`) first and returned the respective alias in `hit_title`. All four aliases exist in its detail record. Native search covers alternate and non-Latin titles; preserve Unicode and `hit_title`.

Matching is not exact: these searches returned 1,037, 522, 5,238, and 12 hits respectively. Exact-title resolution must compare candidates rather than equate every hit with the requested title. Unknown: complete tokenization, transliteration, normalization, and ranking rules.

## Releases and public reviews

**Documented:** `/releases/search` uses string `search` and `search_type: "series" | "regular"`; it has no documented `series_id` search property. `/reviews/search` does have integer `series_id`.

**Observed release behavior:**

- `{ "search_type": "series", "search": "17360452316", "perpage": 5, "include_metadata": true }` returned 2,152 Naruto releases; all five records' `metadata.series.series_id` matched.
- Substituting `search: "Naruto"` in that request returned 10,000 hits and unrelated recent releases. A title in series mode is not safe: resolve the series first and pass its decimal ID as a string. The 10,000 value is observed, not proof of an exact catalogue total or a documented cap.
- In `search_type: "regular"`, the same numeric string returned zero hits, whereas `search: "Naruto"` returned 3,733. Regular mode is title search, not an exact series-ID lookup; its total differs from the ID-scoped result. Default mode when omitted remains unverified.

**Observed public access:** `/series/search`, `/series/{id}`, `/categories/search`, `/releases/search`, `/reviews/search`, and `/reviews/38` all returned HTTP 200 without authentication. Reviews search for Naruto returned IDs 38, 472, and 123; review 38 returned a full `body` (4,172 characters), author, series, and review scores. Search records instead expose `body_excerpt`. Do not require user credentials for these ordinary reads.

**Spec caveat:** root `security` declares bearer JWT auth, and releases search explicitly declares it too, despite the successful anonymous probes. The spec introduction says most functions are public and user-based functions need an account. Do not infer universal authentication requirements from inherited security metadata. Authenticated/pending/private operations were not tested.

## Rate limit and use policy

The official OpenAPI `info.description` requires attribution to MangaUpdates, reasonable request spacing, and caching. It prohibits deceptive/fraudulent use, illegal activity, spam, and database damage; disclaims availability/data warranties; and says the service and policy may change.

**No numeric API quota was found** in that policy or the extracted API descriptions. Sampled responses exposed no rate-limit or Retry-After headers. This does not establish an unlimited quota. The two-second research spacing is a local choice, not a published MangaUpdates limit. Do not advertise a guessed requests-per-second number as official. Cache and serialize requests; treat any future throttling response according to its status and headers. Enforcement thresholds were intentionally not load-tested. These findings cover the published API policy, not a separate legal review of all website terms.
