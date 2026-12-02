# Automatic portfolio project categories

Refreshes every six hours on the default branch and on relevant pushes. Updates only the three marked blocks in README.md.

- Academic projects: academic or academic-project topics, or the two existing academic repositories.
- Completed & published projects: completed topic = Completed; public repositories with a published release = Published (not assumed complete).
- In development: in-development = In progress, on-hold = On hold; otherwise created or pushed within 90 days = Recently active. An explicit development topic overrides published-release routing.
- Priority: confidential/portfolio-hidden exclusions, academic, completed, on-hold, in-development, public release, recent activity. Forks, archived repositories and the profile itself are excluded.
- Private projects are aggregated within each category. The single topic portfolio-public-name explicitly authorizes displaying a private repository name in its applicable category, without changing its classification. Removing the topic restores anonymous aggregation on the next successful update. Never publish private descriptions or links. Git history retains previous disclosures. Use confidential to exclude completely.
- Without PORTFOLIO_METADATA_TOKEN, only public repositories are queried. The fine-grained PAT needs all owned repositories and Metadata: read only. Keep it in the repository Actions secret. GITHUB_TOKEN commits README changes separately.
- Scheduled execution requires the workflow on the default branch. No external server.

Test: node scripts/update-profile-projects.mjs --test.
