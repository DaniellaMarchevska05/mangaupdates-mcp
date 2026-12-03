# Security

The default stdio server runs locally. Streamable HTTP binds to loopback by default and checks
Host and Origin headers. It does not implement user authentication or OAuth. Put an authenticated,
TLS-terminating gateway in front of any remotely accessible deployment; preserve a permitted
localhost Host header on the upstream hop. Do not expose the container port publicly. Each worker
has its own cache and limiter; run one worker unless you coordinate rate limiting externally.

Only allowlisted GET operations and read-only POST searches can reach the fixed official API.
Tools cannot choose arbitrary URLs, authenticate users, mutate records, or download chapter files.
Descriptions and reviews are untrusted content. Clients must treat them as data and escape any
HTML when rendering. Query text is not added to application logs or telemetry attributes.

Report vulnerabilities through the repository's private vulnerability reporting feature if enabled,
or contact the repository owner privately. Do not post credentials or exploitable details in public
issues. This repository's MIT license covers its code, not MangaUpdates data or third-party content.
