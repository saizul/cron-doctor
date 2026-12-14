# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-14

### Added

- Schedule parser for 5-field expressions, month and day names, steps, ranges, lists and @macros, with plain-English descriptions and next run times (Vixie cron day-of-month / day-of-week OR rule)
- User and system crontab formats (user field), environment lines (PATH, MAILTO, SHELL)
- Checks: invalid fields, unescaped %, bare tool names vs cron's PATH, relative paths, missing user, cron.d file names, CRLF, missing final newline, dom+dow, days 29-31, sudo, overlap without flock, silenced output, empty MAILTO, @reboot, `--check-files`
- Text and JSON output, stdin support, exit codes 0/1/2
