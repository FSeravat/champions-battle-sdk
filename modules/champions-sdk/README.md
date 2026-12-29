# champions-sdk

Public C++ facade and C ABI, compose enabled modes.

Allowed direct SDK dependencies (champions- prefix omitted)

core, domain, live, batch, exporters

The proposed [initial JSON event contract](../../docs/007-json-events.md)
separates raw evidence, interpretation, state and optional local export.
Its versioned schema introduces no runtime API or serializer dependency.
