# Frontend integration contract

Base URL: `/api/v1/`. Use the same origin as the Django session. Paths below end
in `/`. All mutations except uploads use JSON objects and
`Content-Type: application/json`. Uploads use multipart `FormData` and must let
the browser set its boundary. Responses contain real data; an empty database
returns empty arrays/counts, never mock listings or fabricated seller metrics.

## Session and response conventions

Fetch `GET auth/csrf/` first. Keep its `csrf_token`; send it in `X-CSRFToken` on
every POST/PATCH/PUT/DELETE, including login/register. Use
`credentials: 'same-origin'`. Login/register rotate the token: fetch it again
after either operation. Logout is POST. GET requests do not record browsing
history or mutate account state.

```javascript
let csrfToken = (await (await fetch('/api/v1/auth/csrf/')).json()).csrf_token;
const response = await fetch('/api/v1/auth/login/', {
  method: 'POST', credentials: 'same-origin',
  headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken},
  body: JSON.stringify({email, password, remember_me: true})
});
const result = await response.json();
if (response.ok) {
  csrfToken = (await (await fetch('/api/v1/auth/csrf/')).json()).csrf_token;
}
```

Lists return `{count, next, previous, results}` with 12 records per page.
`next`/`previous` are **page numbers or null**, not URLs. Supply `?page=2` and
preserve the current filters. `load more` and page buttons use the same API.
An out-of-range page returns 404. Dates are `YYYY-MM-DD`; timestamps include a
timezone; money uses two-decimal strings and currency is EUR. IDs are integer
database identifiers and must be treated as opaque references.

Errors use `{code, message, field_errors}`. Field errors map field names to arrays
of messages. The frontend owns Bulgarian presentation/translation; machine codes
include `invalid`, `authentication_required`, `forbidden`, `not_found`, `conflict`,
`csrf_failed`, `rate_limited`, `email_unverified`, `invalid_credentials` and
`reauthentication_required`. Expected status codes: 400 invalid input, 401 sign-in
required, 403 forbidden/CSRF, 404 unavailable object, 405 invalid method, 409
conflict, 415 wrong content type, 429 throttled. Successful mutations return 200.

## Authentication and private account

| Path | Method | Body / result |
| --- | --- | --- |
| `auth/csrf/` | GET | `{csrf_token}` and CSRF cookie |
| `auth/register/` | POST | `{email, display_name, password, accept_terms: true}`; creates a signed-in, unverified account |
| `auth/login/` | POST | `{email, password, remember_me: boolean}`; session and own user data |
| `auth/logout/` | POST | `{}` |
| `auth/verify-email/` | POST | `{token}` from emailed link |
| `auth/verify-email/resend/` | POST | `{}`; signed-in user |
| `auth/password-reset/` | POST | `{email}`; same response whether account exists or not |
| `auth/password-reset/confirm/` | POST | `{uid, token, new_password1, new_password2}` |
| `me/` | GET, PATCH | Read own data; patch only `display_name`, `city`, `phone` |
| `me/password/` | POST | `{old_password, new_password1, new_password2}` |
| `me/email/` | POST | `{email, password}`; mails confirmation to new address, keeps old address until confirmed |
| `auth/email-change/confirm/` | POST | `{token}` from new-address confirmation |
| `me/notification-preferences/` | GET, PATCH | Boolean `notify_searches`, `notify_messages`, `notify_price_drops` |
| `me/counts/` | GET | Favorite, unread conversation and unread notification counts |

Email link destinations the frontend must implement:

- `/verify-email/?token=...`
- `/reset-password/?uid=...&token=...`
- `/confirm-email-change/?token=...`

Account type selection does not grant publishing permission. After buyer account
creation, breeders/shelters submit the separate seller application. Unknown role
flags on registration cannot grant staff access. Provider login buttons have no
backend yet.

## Public data and search

| Path | Method | Result |
| --- | --- | --- |
| `catalog/` | GET | Species enum/labels, breed IDs/species/names, city IDs/names |
| `home/` | GET | `count`, `newest`, `recently_viewed`, `sellers`, `species_counts` |
| `listings/` | GET | Approved public cards with filters and pagination |
| `listings/facets/` | GET | Same filtered total and species/breed/seller-type counts |
| `listings/<id>/` | GET | Detail, ordered photos, completed/planned health, parents/litter, review timeline and `similar` |
| `sellers/` | GET | Paginated approved seller directory |
| `sellers/<id>/` | GET | Public profile, `listing_count`, first 12 listings, linked litters and current user's `following` |
| `upcoming-litters/` | GET | Expected litters from approved sellers; separate from animal offers |
| `listing-photos/<id>/` | GET | Photo stream, public only while its listing is public; owner/reviewer can preview drafts |

Query keys for listings/facets:

| Key | Accepted values |
| --- | --- |
| `q` | Search animal name, breed or seller name |
| `species` | `dog`, `cat`, `reptile`, `fish`, `exotic` (last two together) |
| `breed` | Repeatable breed ID, e.g. `breed=1&breed=2` |
| `seller_type` | Repeatable `breeder` or `shelter` |
| `city` | City name from catalog, e.g. `София` |
| `seller` | Seller ID |
| `min_price`, `max_price` | Nonnegative EUR decimals |
| `age_band` | `under_6m`, `6_12m`, `1_3y`, `3y_plus`; non-overlapping calendar-month bands |
| `sex` | `male`, `female`, `unknown` |
| `pedigree`, `parents_on_site` | Strings `true` or `false` |
| `sort` | `newest` (default), `price_asc`, `price_desc`, `age_asc`, `age_desc` |
| `page` | Positive page number |

Facets count the **current filtered results**, including the current facet's own
filter; they are not counts calculated with each facet removed. The upcoming-
litter switch must use the separate endpoint, not pretend an unborn litter is
an age-eligible animal offer. Age comes from birth date, never mock age text.

Public card fields include `id`, `name`, `species`, `sex`, `breed`, `birth_date`,
`age_days`, `city`, `price`, `price_type`, `currency`, `availability`,
`available_from`, `cover_image`, `seller`, `published_at`, `proof`.
`proof.vaccinations` counts completed doses only. Comparison uses these existing
fields for two or three selections and does not need a persistent server model.
Raw documents, emails and phone numbers are excluded from public listing data.

## Seller account and listing creation

| Path | Method | Payload |
| --- | --- | --- |
| `me/seller/` | GET, POST, PATCH | Seller fields below; GET also returns private state and evidence download links |
| `me/seller/documents/` | POST multipart | `image` registration evidence |
| `seller-documents/<id>/` | GET | Private download; owner or authorized reviewer |
| `me/listings/` | GET, POST | Own offers; POST creates a draft, accepts `{}` or listing fields plus nested `animal` |
| `me/listings/<id>/` | GET, PATCH, DELETE | Owner detail/draft save; DELETE withdraws offer |
| `me/listings/<id>/photos/` | POST multipart | `image`, optional `position` (defaults to append) |
| `me/listings/<id>/photos/<photo_id>/` | PATCH, DELETE | Reorder with `{position: 0}` or delete |
| `me/listings/<id>/documents/` | POST multipart | `image`, `kind`: `passport`, `vaccination`, `pedigree`, `origin`, `cites` |
| `me/listings/<id>/documents/<document_id>/` | DELETE | Removes linked evidence and invalidates approval |
| `animal-documents/<id>/` | GET | Private download; owner or authorized reviewer |
| `me/listings/<id>/health-records/` | POST | `kind`, `date`, `description`, `veterinarian`, `planned` |
| `me/listings/<id>/health-records/<record_id>/` | PATCH, DELETE | Update supplied fields or remove a health record |
| `me/listings/<id>/submit/` | POST | `{}`; validates complete offer, queues staff review |
| `me/listings/<id>/availability/` | POST | `{availability: "available" / "in_talks" / "found_home"}` |
| `me/breeding/parents/`, `me/breeding/litters/` | GET, POST | Own parents or litters |
| `me/breeding/parents/<id>/`, `me/breeding/litters/<id>/` | PATCH | Update own breeding record; invalidates linked listing approvals |

Seller fields: `name`, `kind` (`breeder`/`shelter`), `city`, `locality`,
`description`, `registration_number`, `visit_guidance`, `established_year`.
Only staff change verification. Edits to seller profile or evidence return it to
pending; a suspended seller remains suspended.

Listing fields: `description`, `city`, `locality`, `price`, `price_type` (`sale`,
`adoption_fee`, `free_adoption`), `available_from`, `visit_guidance`.
Nested `animal` fields: `name`, `species`, `breed` (ID/null), `sex`, `birth_date`,
`litter` (ID/null), `microchip` (15 ASCII digits as a string/null),
`passport_number`, `chipped_on`, `vet_clinic`, `pedigree`, `color`,
`adult_weight`, `socialization`, `captive_bred`, `feeding_independently`,
`cites_required`. Dates are ISO dates. Do not send grouped spaces in chip IDs.
No client-provided `owner`, `seller`, moderation `status` or `version` is writable.

```json
{
  "description": "Listing description",
  "price": "950.00",
  "available_from": "2026-12-19",
  "animal": {"name": "Мечо", "species": "dog", "breed": 1}
}
```

Parent fields: `name`, `species`, `sex`, `birth_date`, `health_summary`, `on_site`.
Litter fields: `name`, `species`, `expected_date`, `birth_date`, `declared_size`,
`mother` (ID/null), `father` (ID/null). Parent and litter references must belong
to the seller and match species/sex; a born litter date must match its animals.
Health kinds: `vaccination`, `deworming`, `microchip`, `passport`, `examination`.
Future procedures require `planned: true`. They do not prove completed care.

Uploads accept actual JPEG/PNG/WebP images up to 10 MB and 25 megapixels, with
20 photos and 20 evidence images per offer. PDF uploads are not currently
supported. Public photos are normalized to JPEG with maximum dimension 2400.

Draft saves permit incomplete required publishing data. Submission returns field
errors for missing requirements, including four photos, age/documentation and
seller approval. Flow: `draft -> pending_review -> published/rejected`; correcting
an offer returns it to `draft`. Approval is a staff action at `/admin/`, not a
seller API. Availability is separate. A closed offer must be edited, resubmitted
and approved to reopen. The preview always uses the private owner endpoint.

## Favorites and other private state

| Path | Method | Payload / result |
| --- | --- | --- |
| `me/favorites/` | GET | Saved offers; `sort=saved` (default), `price`, `age` |
| `me/favorites/<listing_id>/` | PUT, DELETE | Idempotent favorite/unfavorite |
| `me/follows/` | GET | Followed approved sellers |
| `me/follows/<seller_id>/` | PUT, DELETE | Idempotent follow/unfollow |
| `me/searches/` | GET, POST | `{name, filters: {...}, alerts_enabled: boolean}` |
| `me/searches/<id>/` | PATCH, DELETE | Own search edits/toggle/deletion |
| `me/recent-views/` | GET, POST | GET recent cards; POST `{listing_id}` explicitly records a view |
| `me/notifications/` | GET | Private event feed, newest first |
| `me/notifications/<id>/read/` | POST | `{}` |
| `sellers/<id>/reviews/` | GET, POST | Public approved reviews; POST `{text}` queues moderation |
| `listings/<id>/reports/` | POST | Signed-in report `{reason}` for staff |

Saved filters use the search query names, strings for scalar values, and arrays
of strings for `breed`/`seller_type`. `page` is excluded. Empty filters `{}` match
all public offers. Each search includes a `new_count` for the preceding 24 hours;
that is not a permanent unread counter. Max 30 saved searches per account.
Closed offers remain in favorites for up to 60 days; suspended or private offers
are hidden immediately. Public detail endpoints do not reveal closed offers.
Favorite cards provide their stored summary during retention; the saving account
can still fetch their photos during that period, while other visitors cannot.

Reviews require a buyer conversation with a seller reply, cannot target yourself,
and are limited to one per account/seller. They appear only after staff approval
and are never labeled verified purchases.

## Conversations and phone consent

| Path | Method | Payload / result |
| --- | --- | --- |
| `conversations/` | GET | Private inbox, ordered by latest activity |
| `conversations/` | POST | Initial inquiry shape below; requires verified email |
| `conversations/<id>/` | GET | Participant-only thread summary and eligible contact information |
| `conversations/<id>/messages/` | GET, POST | Newest-first paginated messages; POST `{text, client_id}` |
| `conversations/<id>/read/` | POST | `{message_id}` from the thread or `{}` for latest; advances only caller's position |
| `conversations/<id>/phone-consent/` | PATCH | Buyer only: `{share_buyer_phone: boolean}` |

```json
{
  "listing_id": 1,
  "text": "Здравейте! Може ли да уговорим посещение?",
  "client_id": "5aef2c34-6aba-431f-9ea8-192a057d386b",
  "preferred_visit": "Събота преди обяд",
  "party_description": "Двама възрастни",
  "share_buyer_phone": true
}
```

Use `seller_id` instead of `listing_id` for a general seller inquiry. One thread
exists per buyer/listing or buyer/seller-general pair. Generate a UUID `client_id`
for every new message, and **reuse the same UUID and text for a network retry**.
Different text with the same UUID returns 409. This prevents duplicate initial
messages when the send button/request is retried.

The server ignores client-supplied sender, recipient and reply/read status.
`buyer_phone` is null until a seller has actually replied and buyer consent is
true. The eligible seller then receives the buyer's current phone. Revoking
consent hides it on subsequent requests; a seller cannot set the buyer's consent.
The seller's phone is not shared. Visit preferences are free text, not a confirmed
booking. Poll inbox/counts while active; no WebSocket or browser-push service is
configured. Message emails are queued for the management-command worker.
