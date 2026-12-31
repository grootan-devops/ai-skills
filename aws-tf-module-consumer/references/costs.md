# What it costs

A **fixed price** is paid also when nobody uses the thing. Look up today's price each time, with `scripts/prices.py`: it reads
the public price lists of AWS and needs no AWS login. Never take a price from memory or from a file.

## For each module

1. **Is there a fixed price?** `price while idle` in `catalog.py show <module>` says it, and which inputs add one. Read the
   README of the module for each feature that you turn on.
2. **Which size, and how many?** From `catalog.py values <environment> <module>` and the inputs that you set. Count what belongs
   to it: disks, public IPv4 addresses, each zone, each copy, the endpoints that it needs, over all calls of the module.
3. **Look it up**, for the size and the Region of that environment:

   ```bash
   python3 <skill>/scripts/prices.py services <word>                             # the service code; no match: all codes, take the service that it belongs to
   python3 <skill>/scripts/prices.py find <code> --region <region> <words>        # rows that have all words
   ```

   For a server the words are `BoxUsage:<type> Linux`, and the line is the one without extra software. On exit 3 the list is
   big: tell the user its size, then run again with `--big`. A list is kept for a week; an `OLD list` is named with its date.
4. **Find the level** of what **one environment** pays for this module, price times number:

   ```bash
   python3 <skill>/scripts/prices.py level <price>/hx<number> <price>/mox<number>
   ```

   Write each item as one word, such as `<price>/hx2`. The level says if you may suggest it, must name a cheaper way, need a yes,
   or need DevOps. **Do what it says**, also for a common service.
5. **Not in the price list?** Some prices are only on web pages: open the pricing page of AWS and name it in your answer. No
   price there: it is unknown, give `unknown` to `level`, and ask DevOps.

## Keep it small

**High availability and more performance stay off in every environment, also in prod:** one copy, one gateway, no standby, the
smallest size. They come only when somebody asks, and you name the price before. Say in the README of the project what prod
then lacks.

**ARM is the default** where a module offers it and it costs less, also for a server type that you choose: compare both prices.
Images and programs must be built for it. Look at the `Dockerfile` and the pipeline, or ask, before you write the call: an
image for another processor does not start. Take Intel when the app needs it, and say what it costs more.

Security, encryption, backups, recovery and deletion protection are never cut to save money.

## At the end

Review all fixed prices of the project once: is each one needed, and can it be smaller or shared? Report the sum for each
environment with the unknown ones apart, the Region and the date of the price lists, and that it is without usage and tax.
`level` with all items of an environment adds them up; take only the sum from that line. For usage and a real estimate, take
[the toolkit](./aws-toolkit.md).
