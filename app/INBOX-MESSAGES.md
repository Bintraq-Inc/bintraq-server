# Inbox messages: backend contract for frontend review

## Your task

Compare the React frontend with the backend behaviour described here.

1. Find all code that fetches, types, filters, displays, counts or marks inbox messages. Search for `/messages/`, `mark-read`, `message_type`, `related_id` and `is_read`. Include mocks, fixtures and tests.
2. Work through the [checklist](#checklist).
3. Report your findings in the [requested format](#report-format). Do not change any code until the findings have been approved.

This file describes the backend as of 2026-12-27. If the frontend needs something the backend does not offer, report it as a backend request. Do not invent endpoints or fields.

## What changed

| Event | Before | Now |
| --- | --- | --- |
| Pickup, missed pickup or subscription created by USSD | 2 messages | 1 message |
| Same records created by the API or Django admin | 1 short message | 1 message, in the same detailed format as USSD |
| Subscription status changed through the API | 2 messages, both saying "active" even when it ended | 1 message naming the new status |
| Subscription saved without a status change | "Updated ..." message | No message |
| Data restored with the backend's `loaddata` command | Extra messages | No extra messages |

The endpoints and JSON fields did not change. Only the number of messages and the text in `content` did.

**Existing messages were not rewritten.** The inbox still contains old wording and old duplicates, so the frontend must handle both formats.

## API

Base path: `/api/v1`. Authentication uses a staff session cookie, so requests must include credentials.

| Request | Purpose |
| --- | --- |
| `GET /messages/` | Paginated list, newest first |
| `GET /messages/{id}/` | One message |
| `POST /messages/{id}/mark-read/` | Mark as read; no body needed; returns the updated message |

- `mark-read` needs the `X-CSRFToken` header. Use the `csrfToken` value from the JSON body of `GET /auth/csrf/`, and fetch it again after login, because login replaces the token.
- Do not read the token from the `csrftoken` cookie. It is not HttpOnly, but it belongs to the API's host, so a portal on another hostname cannot read it. It appears to work locally only because both run on `localhost`.
- All staff can read messages. Marking as read requires a superuser, the `operators` or `administrators` group, or permission to change messages. Other staff, including standard `cashiers` and `read_only` users, get 403.
- To decide whether to show the control, check for `messages.mark_read` in `permissions` from `GET /auth/me/`. Do not use `records.edit`: cashiers have it but cannot mark messages as read.
- Creating, editing and deleting messages return 405. There is no "mark as unread" or "mark all as read" endpoint.

### List response

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 4,
      "message_type": "subscription",
      "related_id": 1,
      "phone": "+211912345678",
      "content": "Weekly subscription for +211912345678 is now ended",
      "created_at": "2026-12-27T00:11:38.957446+02:00",
      "is_read": false
    }
  ]
}
```

### Fields

| Field | Type | Notes |
| --- | --- | --- |
| `id` | number | |
| `message_type` | string | `scheduled`, `missed`, `subscription` or `dustbinapplication` |
| `related_id` | number | ID of the related record; which kind depends on `message_type` |
| `phone` | string or null | `null` for `dustbinapplication`, and when the related record was deleted |
| `content` | string | Plain text for people to read; may contain `\n` line breaks |
| `created_at` | string | ISO 8601 with a time zone offset |
| `is_read` | boolean | |

`related_id` points to these resources:

| `message_type` | Resource |
| --- | --- |
| `scheduled` | `/waste-pickups/{id}/` |
| `missed` | `/missed-pickups/{id}/` |
| `subscription` | `/subscriptions/{id}/` |
| `dustbinapplication` | `/dustbin-applications/{id}/` |

The related record may have been deleted, so a 404 is possible.

### Query parameters

| Parameter | Notes |
| --- | --- |
| `page`, `page_size` | Default 25 per page, maximum 100 |
| `message_type` | `scheduled`, `missed`, `subscription` or `dustbinapplication` |
| `is_read` | `true` or `false` |
| `phone` | Partial match against the number exactly as stored; spaces are not removed. Never returns dustbin application messages. Encode `+` as `%2B`; an unencoded `+` becomes a space and matches nothing |
| `start_date`, `end_date` | `YYYY-MM-DD`; also accepted as `date_from`, `date_to` |
| `ordering` | `created_at` or `is_read`; prefix with `-` to reverse |

The `q` text search has no effect on this endpoint.

## Message text

Examples of new messages. Do not extract data from this text.

```text
New Scheduled Waste Pickup:
Name: Resident
Phone: +211912345678
Sector: Residential
Waste Type: General
Address: Juba
Pickup Day: Monday
Pickup Time: 8:00 AM - 10:00 AM
Amount: 13000.00 UGX
```

```text
New Missed Pickup Report:
Phone: +211912345678
Sector: Residential
Waste Type: General
Address: Juba
Pickup Day: Monday
Comments: Truck never came
```

The `Comments` line appears only when comments were given.

```text
New Subscription:
Phone: +211912345678
Type: Weekly
Sector: Residential
Amount: 10000.00 UGX
End Date: 2027-01-02 22:11:38
```

```text
Weekly subscription for +211912345678 is now ended
```

Old messages still in the inbox may look like this:

```text
New scheduled pickup for Resident (+211912345678) on Monday at Morning
Missed pickup reported for +211912345678 on 2026-12-01 09:30
New Weekly subscription by +211912345678 for 10000.00 UGX
Updated Weekly subscription by +211912345678 to active
```

Old "Updated ... to active" messages are unreliable, because they said "active" even when the subscription had ended. For the real status, use the `active` field from `/subscriptions/{id}/`, which is `active` or `ended`.

## Checklist

**Message text**
- [ ] `content` is only displayed. No code splits it, matches it with a regular expression, or searches it for words such as "New", "Updated" or "active".
- [ ] Icons, labels, links and grouping use `message_type` and `related_id`, not the text.
- [ ] Amounts, dates and statuses come from the related resource, not the text.
- [ ] Line breaks are visible, for example with CSS `white-space: pre-line`.
- [ ] `content` is rendered as text, never as HTML. It includes text typed by residents.
- [ ] Long, multi-line messages fit the layout, including lists, notifications and small screens.

**Message counts**
- [ ] No workaround hides duplicates, halves counts or skips every second message. New messages are no longer doubled.
- [ ] Nothing expects a message after every subscription edit. Only status changes create one.
- [ ] Unread totals use `count` from `?is_read=false`, not the length of the current page.

**API contract**
- [ ] Types match the field table, including `phone` being nullable.
- [ ] `dustbinapplication` and unknown message types are handled without errors.
- [ ] Filters send the documented values, and nothing depends on `q`.
- [ ] Pagination is followed; the list is not assumed to be complete.
- [ ] Mark as read uses `POST /messages/{id}/mark-read/` with credentials and the CSRF token from the response body, refreshed after login.
- [ ] The mark-as-read control is shown only when `/auth/me/` returns `messages.mark_read`.
- [ ] A 403 from mark as read is handled, and any optimistic update is undone.
- [ ] There are no controls for unsupported actions: create, edit, delete or mark as unread.
- [ ] A deleted related record does not break the page.

**Refreshing and tests**
- [ ] After creating a record or changing a subscription's status, the message list and unread count are refreshed.
- [ ] Mocks, fixtures and tests use the new wording and counts, plus at least one old-format message.

## Report format

Start with a one-paragraph summary: compatible, or changes needed. Then list the findings:

| Severity | Checklist item | File and line | What the frontend does | What the backend does | Suggested fix |
| --- | --- | --- | --- | --- | --- |

- **High:** errors, wrong data shown, or an action that fails.
- **Medium:** misleading counts, missing states, or poor display.
- **Low:** outdated mocks, types or comments with no effect on users.

Also list the checklist items that passed, anything you could not verify, and any backend requests.
