# Bindings

Language adapters consume the public C ABI only. Keep runtime-specific ownership and marshalling here.

Follow the proposed [native memory conventions](../docs/006-native-memory.md).
Keep one native owner per operation and provide deterministic close or dispose.
Retain callback functions and context through completion, catch language
exceptions inside callbacks and deep-copy any result that must outlive one.
Only cancellation is callback-safe. Dispose outside callbacks; clear the
local handle so repeated close is harmless. Use matching SDK release
functions for SDK allocations and the language runtime for caller-owned copies.
