# Automatic development projects

The workflow refreshes the README every six hours on the default branch, and on relevant pushes. Only the marked section is replaced.

## Rules

- Recently created or pushed repositories (90 days) are shown as Recently active, unless excluded. This is not proof of active development.
- Topics: in-development = explicitly active; on-hold = paused; completed, academic, academic-project, portfolio-hidden, confidential = excluded.
- Forks, archived repositories, the profile itself, the two existing academic repositories and Deskflow SyncFix are excluded. Public repositories with published releases are excluded unless explicitly in-development.
- Private repositories are counted by status, not named, by default. Only BOTH in-development and portfolio-public-name explicitly opt a private repository into publishing its name. Never publishes private descriptions or links. Public Git history retains previous disclosures; use the opt-in only with informed consent.
- Without PORTFOLIO_METADATA_TOKEN, only public repositories are queried. To include private ones, create a fine-grained PAT for your own account with all repositories and only Metadata: read, then save it as a repository Actions secret named PORTFOLIO_METADATA_TOKEN. Do not commit the token. GITHUB_TOKEN is used separately to commit README changes.
- No extra server, no recurring API subscription. Scheduled execution requires the workflow to be on the default branch.

Run node scripts/update-profile-projects.mjs --test for synthetic privacy and classification checks.
