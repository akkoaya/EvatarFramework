# Migration To EvatarFramework

This repository moved from a product-oriented Evatar voice foundation to the
reusable EvatarFramework SDK and reference runtime. The migration is breaking
because the former names had no production consumers.

## Renamed Contracts

| Former | Current |
| --- | --- |
| Python distribution and package evatar | evatar-framework / evatar_framework |
| EVATAR_* settings | EVATAR_FRAMEWORK_* |
| evatar.session.events | evatar.framework.session.events |
| evatar.audio.* pipes | evatar.framework.audio.* |
| Native protocol v2 | Native protocol v3 |
| evatar::audio | evatar_framework::audio |
| EVATAR_WITH_WEBRTC | EVATAR_FRAMEWORK_WITH_WEBRTC |
| web/ | examples/browser-voice-client/ |

There are no compatibility aliases, duplicate environment lookups, dual event
topics, legacy named pipes, or C ABI forwarding symbols.

## Module Moves

Core contracts moved under evatar_framework.core. LiveKit and native endpoint
code moved under integrations. Model adapters moved under providers, runnable
services under runtime and workers, and maintenance commands under tooling.

Reference commands now use fully qualified modules such as:

~~~text
python -m evatar_framework.runtime.agent dev
python -m uvicorn evatar_framework.runtime.web_app:app
python -m evatar_framework.tooling.prepare_models
~~~

Deployment environments must rename every EVATAR_ variable before upgrading.
Native Gateway and Python native clients must be upgraded together because
protocol v3 intentionally rejects v2 frames and control messages.

## Product Separation

Digital-human rendering and the Evatar product frontend are no longer repository
responsibilities. The browser voice client remains only as an external-consumer
example. Product code should move to a separate Evatar repository and consume
the framework API and event stream.
