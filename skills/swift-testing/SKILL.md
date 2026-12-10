---
name: swift-testing
description: Write, organize, or migrate Swift tests with Swift Testing following BrightDigit's layout (`<Type>Tests+<Category>.swift`, static test data, helpers on the production type, `Platform` gates). Use when adding a test target or suite, splitting a large suite, converting XCTest tests, or reviewing test organization in a Swift package or app.
---

# Swift Testing, the BrightDigit way

The rules and their reasons are in the standard: [Organizing tests with Swift Testing](https://github.com/brightdigit/standards/blob/main/testing/swift-testing.md). Read it before writing tests; this skill only says how to apply it and doesn't restate it.

## Before you write

1. Read the target's existing tests. If it already follows one consistent layout, match it, and mention a migration to the standard's layout as a follow-up rather than mixing two layouts.
2. Decide simple or hierarchical for the type under test, as the standard describes.

## Writing a hierarchical suite

1. Create `<Type>Tests.swift` holding only the empty `@Suite` enum `<Type>Tests`.
2. For each category, create `<Type>Tests+<Category>.swift` with one struct named for the category alone, using the standard's category names where they fit.
3. Never name a test-target type after a production type: it shadows the production type and calls to it stop compiling.
4. Put test data in `private static let` constants, read through `Self.`.
5. Put shared helpers in `<Type>+TestHelpers.swift`, extending the production type, in the test target.
6. Add `// MARK: -` sections in the standard's order.
7. For OS-dependent tests, add or reuse `Platform` in the test target and gate the suite with `.enabled(if:)`. Use `#if os(…)` for whole platforms: `os()` doesn't work inside `.enabled(if:)`.

## Migrating from XCTest

Convert a whole file at a time with the standard's conversion table, then split it into categories if it is large. Leave UI tests and `measure` performance tests on XCTest.

## Done when

- `swift test` passes (or the app's test scheme does), and the new tests show up under the expected suite names in its output.
- Every file name matches the types it declares.
- No test-target type shares a name with a production type.
