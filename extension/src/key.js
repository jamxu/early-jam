// Jam's publishing public key (jam-site/keys/jam-signing.pub.pem): every bloom file must be signed with it.
// test/bloom.test.mjs fails if this drifts from the published key; build.mjs --key replaces it for local testing.

export const JAM_KEY = { id: "859747082aacb790", spki: "MCowBQYDK2VwAyEAau5NdqgiDbv82kVmYB45CCmFyqFgpNs3bR4D9GRzaao=" };
