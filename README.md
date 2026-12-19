# KayOS Protocol

_Status: Working Draft_

The blueprint / shape for a client (called a "Vessel") in the KayOS network + the membrane clients use to interact with each other to form collective minds. 

For the motivation behind this work, see [Why is it called a KayOS Vessel?](https://blog.kayos.ai/p/why-is-it-called-a-kayos-vessel).

See [vessel-toolkit/new-vessel.md](vessel-toolkit/new-vessel.md) for a helper toolkit that creates a minimal vessel compatible with the KayOS protocol.

### References

- [DFOS](https://github.com/metalabel/dfos#dfos), an open protocol for identities, signed records, and delegated permissions.
- [ORI's starter template for open research notebooks](https://dev.to/defenderofbasic/host-your-obsidian-notebook-on-github-pages-for-free-8l1), a minimal kind of vessel that costs $0 to host. Almost 400 people created ones for themselves and created a network of them.
- [Rhizome Network](https://www.youtube.com/watch?v=wCW5Y_OpcDA) is independently building a very similar protocol, this 30 min talk by John Ash walks through a lot of the principles that we share as well.
- [AT Proto](https://atproto.com/specs/atp), an open protocol for social networks (primarily Bluesky). [Semble.so](http://semble.so/) is an example social network built on it. 
    - Rivals [ActivityPub](https://www.w3.org/TR/activitypub/) (Mastodon)
- Freenet (see https://telemetry.freenet.org/), a spec for a decentralized network of nodes, "content addressable" by making each thing on the network a hash of a WASM module. 
    - They have an [Atlas](https://try.freenet.org/v1/contract/web/771DvtPMwt2PumPyrFvsz7fpvU1gogcmb5qtS1yYEEH9/) service for discovering nodes in the network.
    - Chat apps built on it like [River](https://github.com/freenet/river) get stronger the more users are on it (at the expense of no one chat history being canonical)
- [Twitter Community Archive](https://www.community-archive.org/) is an example of one Vessel that forms a community mind.
- Obsidian's [interoperable.md](https://interoperable.md/) manifesto.
    - See also, Dave Winer's [markdown web](https://rsdoiel.github.io/blog/2026/11/22/The_Markdown_Web.html)
- [Semantic Desktop](https://github.com/vladistan/semantic-desktop), a computing paradigm that applies Semantic Web technologies (like RDF) to a personal computer, transforming isolated files, emails, contacts, and tasks into a single interconnected personal knowledge graph.
- [SQLite as app format](https://sqlite.org/appfileformat.html) would allow an entire vessel's core to exist in a single file + be able to spawn its shape/generate a seed (by just describing the schema). Makes a clear deterministic split between data & shape of the data. 