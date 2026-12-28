# Security

The project runs on one computer. It has no accounts, no personal data and no connection to real equipment.

## Threats and measures

| Threat | Measure | Test |
|---|---|---|
| Somebody on the network writes to the controller | HTTP and Modbus listen on the loopback address. Other hosts are refused by the code | `test_only_loopback_is_allowed` |
| Another program on the computer sends commands | every change needs the random token of a role, new at each start, compared in constant time | `test_every_change_needs_the_right_role` |
| A web page in the same browser sends commands | custom header, no CORS, check of the `Host` header against DNS rebinding | `test_security_headers_and_host_check` |
| The simulation role operates the controller | two separate tokens with separate permissions | same test |
| Harmful or extreme input | closed lists of commands and faults, bounded numbers, no NaN, no extra fields, body at most 4 kB | `test_bad_requests` |
| Script injection in the HMI | text is set as text, never as HTML. Content security policy without inline code | browser tests fail on any violation |
| Commands over Modbus | unit 2 is read-only, unit 1 accepts one checked block | `test_requests_that_must_be_refused` |
| Known holes in dependencies | lock file with hashes, `pip-audit`, Dependabot, CodeQL | CI |
| Secrets in the repository | gitleaks over the complete history | CI |
| Manipulated build | actions pinned to a commit, base image pinned to a digest, minimal permissions, zizmor | CI |

The container runs as an ordinary user with a read-only file system, without capabilities, and publishes the HMI on 127.0.0.1 only.

## Known limits

- Modbus TCP has no authentication. Any program on the same computer can read the values and write actuator commands to the **simulated** device. The controller overwrites them in the next scan.
- HTTP is not encrypted. That is acceptable on the loopback address only.
- The tokens are printed on the console, and in a container they are in its log.
- Anybody who sees the token can act as this role. There are no users and no audit trail.
- One known vulnerability is accepted for now: CVE-2026-137940 in Pillow 13.0.0, a crash in `ImageMath`. The fix is merged and planned for Pillow 13.1.0 (2 January 2027), which was not released on 28 December 2026. CI fails if a Python file here mentions the module. Pillow is a development package for the figures. The application does not install it, and the figure script opens no foreign images. CI ignores this one number for the development packages and accepts nothing for the application.
- Never forward the ports to another network and never point the client at real equipment.

## Reporting

Please report a problem with a [private advisory](https://github.com/Azlaan20/industrial-process-validation/security/advisories/new).
