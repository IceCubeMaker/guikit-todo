# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- Direction (confirmed): a future public product.
- Current primary user: a single personal user (Franz), mainly on a phone,
  capturing and checking off everyday tasks, habits, and events during the day.
- No other audiences are confirmed yet.

## Product Purpose

A fast way to get things out of your head and into a calm daily list:

- capture a task, habit, or event in seconds from one bottom composer;
- see it organised by day (Today first, with a progress bar);
- always know the next actionable step without re-deciding;
- keep recurring habits going without guilt when a day is missed.

Success means capture feels instant and the list answers "what's next?"
without planning overhead. (Confirmed positioning; no numeric success
targets are established yet.)

## Positioning

Todoist-style fast capture — type, press Add, done — in a single list that
combines dated tasks, recurring habits, and timed events, with the next
actionable step spotlit at the top. The differentiator is speed of capture
plus calm next-step clarity, not feature surface area.

## Operating Context

- Phone-first, on-the-go use: capture, check off, reschedule (+1 day),
  and open a task's details from the bottom sheet.
- Currently self-hosted on franz2 and reached over Tailscale
  (`https://franz2.tailf2d239.ts.net:8470`); desktop browsers work too.
- Single-user today: one shared list, no accounts or sign-in.
- Hosting direction (confirmed by owner): people should be able to host
  their own server, keep data only locally, or sync via GitHub or Google
  Drive. Only the self-hosted server path exists today; local-only mode
  and GitHub/Drive sync are intended options, mechanisms undecided.

## Capabilities and Constraints

Current capabilities (all in `server.py` + `static/index.html`):

- One bottom composer/sheet for adding and editing; the same sheet for all kinds.
- Three kinds: tasks (start/do/due dates, checking blocked before the start
  date, subtasks, dependencies), events (required date, optional end
  date/times, location, notes; never checked off or expired), and habits
  (repeat interval in days, next occurrence, strength 0–100 from checkoffs
  vs expired reschedules, optional schedule-from-completion / auto-reschedule
  / allow-in-advance).
- Date-grouped list (Today first with progress, then No date, Overdue,
  tomorrow, next days/weeks/months…); due-date tasks sort first in a group
  and due-today tasks are highlighted.
- Next-step slot at the top of the list: one unblocked, started item
  (overdue/due first, then habits due, then oldest undated), skippable
  for the session; hidden while searching.
- Search at the very top (title, plus event location/notes), keeping
  parent context for matching subtasks.
- Finished section: checked-off tasks move there and auto-delete 1 day
  after completion; undated tasks auto-delete after 7 days unscheduled;
  scheduled tasks expire by default once their day passes.
- Symbol-led UI: guikit line icons with full text on wide screens and
  icon-only (accessibility text retained) on narrow screens.

Constraints and facts to preserve:

- Direction (confirmed): keep the future public/multi-user option open —
  avoid choices that would block accounts or multiple users later.
- Today the implementation is a dependency-free Python stdlib server with a
  single JSON file (`data/todos.json`); there are no accounts, roles, or
  external services. Public/multi-user support is undecided, not attempted.
- Built on the guikit web layer: colours and widgets come from guikit roles
  so the app restyles with the machine theme.

Explicitly undecided: account/multi-user model, hosting/sync mechanisms
(local storage technology, GitHub auth/transport, Google Drive OAuth vs
folder-based sync, conflict resolution), reminders/PWA behaviour,
import/export, and any public hosting/pricing.

## Brand Commitments

- Name: guikit-todo.
- Voice: concise and calm; symbols first on mobile, words retained as
  tooltips/screen-reader text. Anti-perfectionist framing is a confirmed
  direction from the owner ("especially counteracting perfectionism") —
  progress without shame, "good enough" counts as done.
- Identity: same look as the rest of the machine via guikit tokens/widgets;
  no separate brand assets exist yet.

## Evidence on Hand

- Implementation and API docs: `README.md`, `server.py`, `static/index.html`.
- Tests: 34 stdlib unittest cases in `tests/test_server.py` covering CRUD,
  dates, expiry, subtasks, dependencies, habits/strength, unscheduled and
  finished cleanup, events, and static serving.
- Hosting: `deploy/guikit-todo.service` and `deploy/install.sh` (franz2,
  tailnet-only). Live instance is private to the tailnet.
- No testimonials, benchmarks, public users, or press — do not fabricate any.

## Product Principles

1. Capture first: adding anything takes seconds from the bottom composer.
2. One next step: the list should answer "what now?" without re-planning.
3. Good enough counts: finishing imperfectly beats perfecting; missed
   days reschedule neutrally, never as failure.
4. Calm density: progress is visible, pressure is not — no guilt metrics,
   no manual housekeeping (finished/undated items clean themselves up).
5. Mobile-first clarity: usable one-handed on a phone, symbols over prose,
   full words one tooltip away.

## Accessibility & Inclusion

- Established practices: icon-only controls keep ARIA labels and tooltips;
  hidden label text remains available to screen readers; keyboard support
  exists (`/` focuses search, `Escape` closes the sheet, Enter/Space opens
  a task). No formal accessibility standard or user requirement is
  confirmed yet.
