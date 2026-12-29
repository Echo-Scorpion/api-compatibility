# Security reporting

During development, fixes target the latest commit on `main`. No supported
release branches or response-time guarantees have been established.

## Report privately

Use [GitHub private vulnerability reporting](https://github.com/Echo-Scorpion/api-compatibility/security/advisories/new)
when the repository offers **Report a vulnerability**. If that option is
unavailable, contact the repository owner through the private channel used
to arrange access. If you have no private route, request a private contact
method from the maintainer without disclosing the issue. Never put sensitive
details in an issue, pull request, public discussion or CI log.

Include the affected revision, operating system, tool versions, impact and
the smallest safe fictional reproduction. Remove real packet data, secrets,
machine paths and private URLs. Please allow maintainers to assess the
report and coordinate a fix before public disclosure.

## Operating safely

Use trusted, self-contained examples and reviewed tools. Client generation,
policy callbacks and browser playback execute local code. The application
provides no isolation boundary for untrusted input or code. Treat saved
reports as sensitive copies of their inputs. Verify the source of a report
before opening its HTML. File hashes check consistency and provide no
guarantee of authorship.
