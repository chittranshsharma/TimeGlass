# Timeglass

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Confirmed implementation plan: React, TypeScript, Vite, Tailwind CSS, Radix primitives, TanStack Query; Python/FastAPI and PostgreSQL backend. Local-first operation with optional Groq or local Ollama inference.

## Users

Backend developers investigating reproducible API failures and evaluating a developer infrastructure project. The primary workflow is capture, inspect, replay, reduce, and export a regression test.

## Product Purpose

Turn supported recorded backend failures into smaller reproducing scenarios and independently executable tests. Show evidence, actual job state, and capture limitations clearly.

## Operating Context

Runs on a developer's own machine. Core features require no AI subscription or paid infrastructure. Docker execution is an explicit mode and requires a working local engine. Native execution remains available for trusted built-in fixtures.

## Capabilities and Constraints

The dashboard must cover incident/capsule navigation, virtualized timelines, request/response evidence, replay and fixed-revision comparisons, minimization progress/cancellation, import/export, AI provider selection, and local health/storage settings. It must be usable with AI off and must never display fabricated job results or unsupported production claims.

## Brand Commitments

Name: Timeglass. User confirmed a dark interface with clear timelines and evidence panels on 20 October 2026. Plain, precise language; developer terminology where useful. No decorative imagery is required for an investigation tool.

## Evidence on Hand

Actual capture/replay fixtures, PostgreSQL integration tests, and local benchmark files. UI values must come from the API. Demonstration capsules must be labeled as examples rather than production incidents.

## Product Principles

- Evidence precedes explanation.
- Missing capture data and infrastructure are visible states.
- Core operation stays independent of model availability.
- Keys remain local and outside source control.
- A smaller reproducer is not a claim of proven root cause.
