# Python learning guide

Use the running app as an example and a temporary checkout or directory for experiments.

## Stage 1. Values and data

Start in `profiles.py`. Trace `parse_link()` from a string, through parsed URI components and a dictionary of query options, to the validated profile dictionary. The types of `port`, `uuid`, and `alpn` show why input validation matters. Work with synthetic credentials in an example or test.

## Stage 2. Files and state

Read `ProfileStore.edit()` and `SettingsStore.save()`. JSON is a way to exchange data as text. A file object is scoped with `with`. The application writes a temporary file and uses `os.replace()` to avoid a partially written destination. A nonblocking file lock coordinates profile edits. Study `ConfigurationError`, `OperationError`, and `ProfileError` as application-level exceptions.

## Stage 3. Classes and GUI events

`VlessManager` owns widgets and view state. `Connection` is a dataclass grouping observations. `TaskThread` represents a running job. The clicked signal starts a callable, and the finished signal informs the main Qt event loop. The worker performs subprocess or network I/O, and the slot updates Qt widgets. The form fields in `app_pages.py` demonstrate reusable widget groups.

## Stage 4. Networking and subprocesses

Compare `vpn_system.systemctl()` with `connection_check.probe_network()`. One calls an executable with a list of arguments and decodes its output. The other opens an HTTPS URL and validates a small response with `ipaddress.ip_address()`. Both have timeout handling. The GUI provides a sanitized error to explain expected failures.

## Stage 5. Test a boundary

Open a test that replaces a system call with `unittest.mock.patch()`. Keep the application logic real while simulating success or failure at the boundary. Use `TemporaryDirectory` for profiles and backups.

**Challenge.** Add a unit test for an ALPN parsing error, then add an exception case to the network tests. Explain why these tests use different substitutes. Move on to the mocked restore transaction after both tests pass.
