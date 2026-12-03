---
name: unit-test
description: Create or improve unit tests for an existing codebase, run them with the project's native test tooling, and produce a clear test report. Use for test creation, test execution, or unit-test report requests; do not silently install test tools, use production data, or expand into full UI end-to-end testing.
---

# 单元测试

Help the user protect important behavior with maintainable automated tests. The
user may be unfamiliar with testing; explain choices in plain Chinese and ask
before introducing a new dependency or changing the project's test strategy.

## Scope

Prefer fast, isolated tests for business logic, validation, calculations, data
transformations, and state transitions. When a critical rule crosses a
database or application boundary, use an isolated integration-style test if
the project's current test setup supports it, and label it separately in the
report. Do not present UI click-through tests or end-to-end tests as unit
tests.

Use the current request to decide whether to add tests, run existing tests, or
both. Unless the user also asks for a fix, do not change application behavior.

## Workflow

1. Read the applicable repository instructions and inspect the project's
   existing test framework, directories, scripts, package manager, and
   uncommitted changes. Prefer the tools and conventions already used by the
   project.
2. Identify the smallest set of high-value behaviors related to the request.
   Prefer behavior that protects data integrity, permissions, calculations,
   import/export rules, and other high-risk user-visible outcomes. Do not
   invent unrelated acceptance criteria.
3. Before adding any test dependency, configuration that affects the whole
   project, or migration, explain the available approaches, tradeoffs, risks,
   recommendation, and expected visible result. Wait for approval.
4. Add focused tests in the project's normal test location. Keep each test
   isolated, deterministic, and independent of execution order. Use temporary
   directories and test databases; never read, modify, export, or upload the
   user's real ledger, secrets, or production data.
5. Run the narrow tests first, then the relevant full test suite using the
   repository's documented command. Record the exact command and exit status.
   Do not hide failed, skipped, or unavailable checks.
6. When a test fails, determine whether the test, environment, or application
   behavior is faulty. Repair test mistakes when that is within scope. If a
   likely application bug is found, report a concise reproduction and ask
   before changing product behavior. Stop on destructive or
   environment-changing steps that lack authorization.
7. Report coverage only when the project can measure it without unapproved
   changes. Explain that coverage shows which code was exercised, not whether
   every requirement is correct.

## Test design

- Test observable behavior and public interfaces rather than private
  implementation details, file layout, or exact UI wording.
- Cover the happy path, relevant boundaries, invalid input, and state-changing
  failure cases without duplicating the same assertion under many names.
- Follow Arrange-Act-Assert structure and give each test a behavior-focused
  name.
- Do not use real dates, random values, network services, or shared mutable
  fixtures when a fixed clock, temporary resource, or controlled fake is
  practical.
- Do not weaken assertions merely to make a test pass.

## Required report

After running the tests, produce a concise Chinese report with:

1. **结论**: overall result, the number passed/failed/skipped, and whether any
   check could not run.
2. **测试范围**: behaviors and edge cases covered, plus tests added or changed.
3. **执行结果**: exact commands and a pass/fail table per test group.
4. **失败详情**: for each failure, the observed result, expected result,
   likely cause, and whether it is a test or application issue. If none, say
   so directly.
5. **覆盖与限制**: available coverage information and what these tests do not
   verify, especially window interactions, visual layout, and packaging.
6. **改动与建议**: files changed and the smallest safe next step. State
   explicitly whether any dependencies or application behavior changed.

Never claim that the entire application has been proven correct from a unit
test run.
