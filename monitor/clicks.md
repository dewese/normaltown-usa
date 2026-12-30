# Counting referral clicks (no Google login)

Every click on a CrowdHealth or River link requests `/c.gif?p=<partner>&pos=<spot>&from=<page path>`
(see `click_tag()` in build.py). The request shows up in Cloudflare's zone request analytics.

- `p`: `crowdhealth` or `river`
- `pos`: `in_text` (in the article, before the --- rule), `end_cta` (after it), `disclaimer`,
  `short_answer`, `sources`, `hub_link`, `author`, `video` (the line under a page video), `site` (header/footer), `page` (anything else)
- `from`: the page the click happened on

Cloudflare GraphQL (zone `0b7e8d9382b8668881056efa6da5a79f`; the free plan keeps only a few days, so
query day by day and save the totals in monitor/private/):

```graphql
query($z:String!,$s:Time!,$e:Time!){viewer{zones(filter:{zoneTag:$z}){
  httpRequestsAdaptiveGroups(limit:200, filter:{datetime_geq:$s, datetime_lt:$e, clientRequestPath:"/c.gif"},
    orderBy:[count_DESC]){ count dimensions{ clientRequestQuery } } }}}
```

The same clicks also go to GA4 as the `referral_click` event (partner, link_position, link_url, page_path).
Clicks from devices that opened /not-me/ and from local previews are not recorded.
