---
type: "project"
id: "cloud-sync"
title: "Cloud Sync Notes"
url: "example.com/cloud-sync"
tech: "TypeScript, Cloudflare Workers, D1, IndexedDB."
tags: ["typescript", "cloudflare", "cloud", "devops", "pwa"]
weight: 4
order: 1
---
- Built an offline-first notes app that stores data in IndexedDB and syncs to a Cloudflare Worker when online.
- Designed an append-only sync model with per-field timestamps, so 2 devices converge without overwriting each other.
- Deployed the worker with D1 migrations and a simple rollback script.
