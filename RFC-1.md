# KayOS Protocol - RFC 1

_Status: (draft) · 2026-12-17_

### What is a Vessel for?

_This section is non-normative._ 

- Use it as a shared collaboration container (like a github repo)
- Put all your context in (exhaustively) 
- Publish things to the internet (static web pages at minimum)
- Wire up live processes (so not just static data feeds, regularly updating ones)
- Any change in the vessel is visible (like a git repo)

One success metric is whether wiring up your business in a Vessel allows someone to "fork it". What all do you need in order to recreate it? A business at a high level is money going in & out, and goods and services going in & out.

Most importantly it captures someone's prespective. A Vessel is like a vantage point from which you look into the world, which may clarify some things and obscure others. A company is then an amalgamation of the prespectives of all the individuals that make it up. The CEO typically does not "see all", but whatever enters his context shapes the businesses, so trying to put things in there, and keeping certain things out is part of operating the company. 

A vessel does NOT need to BE the source of truth, it needs exhaustively point to all sources of truth so this one vantage point gives you the complete picture. 

> Example: a bakery has a website and an Instagram. They post their holiday hours on Instagram, but people who visit the website don't see it. The Vessel would solve this by picking one source of truth and wiring the other one up to automatically reflect it. The actual operation of this wiring need not be through the Vessel itself, it can be through a third party like a Zapier connection, but the Vessel will show what is connected to what, and how to change it.

Being as portable & dependency free as possible is an aspiration goal, at minimum all dependencies must be known by the operator. 

A Vessel may be a private server on the internet, or it may be your laptop or phone. It may even be a web application. The common thread is that it acts as your cockpit, and you must be able to control who gets access to what, and SEE who is getting access (nothing can leave without you being aware that it left).

### What is a Vessel?

All Vessels have the following components:

- **Owners** - who has access 
- **Keys** - what resources this Vessel has access to 
- **Inputs** - what data flows in & where it comes from
- **Outputs** - what is published (public access or requiring authentication)
- **Loops** - recurring internal processes that operate on any of the resource this Vessel controls
- A **heartbeat** - a basic measure of activity (visibile to whoever the owners decide)

### Actions that Vessels can take

1. Spawn another vessel inheriting its shape
2. Add an owner, or transfer ownership 
3. Add a key (give it access to a resource), an input (consume a data stream), or publish an output (public access, or requiring a key)
4. Create & run internal loops 
