# Reviews, teams, and assignments

## Surface

| Surface | Operations |
| --- | --- |
| `/api/teams/`, `/api/teams/{id}/` | review-team CRUD |
| `/api/teams/{id}/members/` | GET/POST reviewer membership |
| `/api/teams/{team_id}/members/{user_id}/` | DELETE reviewer membership |
| `/api/assignments/` | individual assignment GET/POST/DELETE |
| `/api/teamassignments/` | team assignment GET/POST/DELETE |
| `/api/reviews/` | GET review data |

Organization teams and review teams are unrelated resources with separate ID namespaces.

## Preflight assignments

Individual/team assignment inputs combine application IDs, a review stage ID, and reviewer/team ID. Before POST:

1. resolve the stage and confirm it is a review stage;
2. confirm each application belongs to the stage's program and is eligible for that stage;
3. confirm a reviewer user exists and holds the reviewer role, or confirm the exact review team;
4. list current assignments narrowly to prevent accidental duplicates;
5. plan the exact composite tuple(s) and obtain authority.

Create calls can return 201 without assignment objects. Verify with filtered GETs using each application/stage/reviewer or application/stage/team combination.

## Reviews and destructive changes

Use `/api/reviews/` filters for application, reviewer, score, stage, status, task, and team as supported by the current docs. Review contents can include sensitive scoring and comments; retrieve only the scope required.

Assignment DELETE uses composite fields and also deletes associated review data. Team-assignment deletion has the same review-loss risk. Confirm every tuple and the review cascade, then execute once.

Review-team DELETE can delete assignments by default; the documented `keep_review_assignments=1` switch retains them. Reviewer removal with `unassign=1` can delete that reviewer's team-associated assignments and reviews. Treat each flag as a separate destructive choice, inspect current reviews/assignments first, and verify both membership and retained/deleted work afterward.

Because Apply has no documented idempotency key, do not retry team/assignment writes after an ambiguous timeout without re-listing state.

## Official documentation

- [Review teams](https://smapply.io/api/documentation/#?route=get-/api/teams/)
- [Individual assignments](https://smapply.io/api/documentation/#?route=get-/api/assignments/)
- [Team assignments](https://smapply.io/api/documentation/#?route=get-/api/teamassignments/)
- [Reviews](https://smapply.io/api/documentation/#?route=get-/api/reviews/)
