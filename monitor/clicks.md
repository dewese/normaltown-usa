# Counting referral clicks (no Google login)

Every click on a CrowdHealth or River link requests `/c/<partner>/<spot>/<page path>.gif`
(see `click_tag()` in build.py), for example `/c/crowdhealth/in_text/p/crowdhealth-cost.gif`.
The details are in the path because the Cloudflare plan hides query strings. `_redirects` answers
every `/c/*` request with the 1x1 `/c.gif`.

- partner: `crowdhealth` or `river`
- spot: `offer` (the full CrowdHealth offer card, January 2027 on), `offer_end` (its short repeat),
  `in_text` (in the article, before the --- rule), `end_cta` (after it), `disclaimer`,
  `short_answer`, `sources`, `hub_link`, `author`, `site` (header/footer), `page` (anything else)
- page path: the page the click happened on, without its last slash (`home` for the homepage)

Clicks before January 2027 used `/c.gif?p=...`, which can only be counted as a total.

Cloudflare GraphQL (the free plan keeps only a few days, so query day by day):

```graphql
query($z:String!,$s:Time!,$e:Time!){viewer{zones(filter:{zoneTag:$z}){
  httpRequestsAdaptiveGroups(limit:200, filter:{datetime_geq:$s, datetime_lt:$e, clientRequestPath_like:"/c/%"},
    orderBy:[count_DESC]){ count dimensions{ clientRequestPath } } }}}
```

The daily traffic pull in the private repo runs this and adds the results to its report.
The same clicks also go to GA4 as the `referral_click` event (partner, link_position, link_url, page_path).
Clicks from devices that opened /not-me/ and from local previews are not recorded.
