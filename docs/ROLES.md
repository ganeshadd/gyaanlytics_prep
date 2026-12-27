# Who can do what

Every rule below is checked on the server for every request. The screens only hide what a role can't use.

## Learners and workspaces

| Role | Can |
|---|---|
| Learner | Use the assistants their plan or seat allows, the resume builder, documents, lessons and checks. Sees their own plan, credits, payments and invoices |
| Workspace admin | Everything a learner can, plus inviting people, giving and taking back seats, cohorts, the workspace plan, payments and invoices |
| Workspace trainer | Sees cohorts, progress and assessment results for the workspace |
| Workspace learner | Uses the assistants their cohort is given, paid for by the workspace |

People outside a workspace get "not found" for its pages, so a workspace's ID reveals nothing. Non-administrators get "not found" for every administration page.

## Staff

| Permission | Owner | Finance | Support |
|---|---|---|---|
| Overview and health | Yes | Yes | Yes |
| People: view, notes | Yes | Yes | Yes |
| People: suspend, restore, confirm email, log out everywhere | Yes | | Yes |
| People: give, extend, pause or end plans; add or remove credits | Yes | Yes | |
| People: reset two-step login, change login email, delete account, change staff roles | Yes | | |
| Workspaces: view; give, extend, pause or end plans; credits | Yes | Yes | |
| Payments: list, invoices, accountant export, refunds, approving link payments | Yes | Yes | |
| Help requests and reports | Yes | | Yes |
| Assistants and prompts, knowledge, AI models, plans and prices, offers, payment setup and links, settings, audit trail | Yes | | |

Rules that apply to everyone:

- **Staff can't use special-case actions on their own account.** That covers suspending themselves, giving themselves plans or credits, and changing their own role.
- **Only owners can act on other administrators' accounts.**
- **There's always at least one owner.**
- **Staff need two-step login to open administration** when `ADMIN_REQUIRE_2FA` is on, or when they've turned it on.
- **A role change takes effect at the person's next login.** Their sessions end when it changes.
- **Every staff action goes in the audit trail with its reason.**

Roles are defined in one table in `backend/app/deps.py` (`PERMISSIONS`).
