# Vinyl-Mind specification, version 1 (copy)

An unchanged copy of `spec/v1/` of the [Vinyl-Mind](https://github.com/michaelpietzsch/vinyl-mind) repository (last
changed there in commit `67525f4`: `informative`, feature version 1 stable), the contract between a station and a
hub. The tests check what the station
sends against these schemas and the station's shared scaling against `features.json`; the station itself does not
read them. When the specification changes, copy the directory again and adapt the station.

`signing-vectors.json` is a copy of the file of the same name in `spec/`: keys, signed requests, the succession of the
server key and the proof of a change of key, for Ed25519 and ML-DSA-87 (`spec/signing.md`, hub version 0.2). The
private keys in it are public; never use them.

`examples/invalid/` holds documents a hub must refuse; the station's own validators refuse them too.
