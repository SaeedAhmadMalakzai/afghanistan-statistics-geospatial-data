# Security

## Reporting a problem

Please do not open a public issue for a security problem.

Use GitHub's private report instead: on this repository open the **Security** tab and choose **Report a vulnerability**. Only the maintainer can read it.

Say what you found, how to reproduce it, and what someone could do with it. I read these reports and will answer as soon as I can.

## What counts

- Anything that lets a visitor of the public site change data, read something that is not public, or reach the admin page.
- A way around the sensitive-site rule: a location of the excluded kinds (substations, power lines, masts, military, police, intelligence, prison, embassy or consulate sites) that reaches the map, the API, the tiles or the search.
- A secret, a personal detail or a local file path that ended up in the repository or in the public copy of the database.

## Supported version

Only the `main` branch is maintained.
