xquery version "3.1";

declare namespace output = "http://www.w3.org/2010/xslt-xquery-serialization";
declare option output:method "json";
declare option output:indent "yes";

declare variable $families as xs:integer external := 3;
declare variable $variants as xs:integer external := 3;
declare variable $replicas as xs:integer external := 4;
declare variable $conflictPct as xs:integer external := 67;
declare variable $selfTest as xs:string external := "false";

declare function local:family-catalog() as array(*) {
  [
    map {
      "key": "checkout-latency",
      "words": ["checkout", "latency"],
      "title": "Checkout latency",
      "scope": "shop.checkout"
    },
    map {
      "key": "queue-depth",
      "words": ["queue", "depth"],
      "title": "Queue depth",
      "scope": "worker.queue"
    },
    map {
      "key": "cache-hit-ratio",
      "words": ["cache", "hit", "ratio"],
      "title": "Cache hit ratio",
      "scope": "edge.cache"
    },
    map {
      "key": "pool-wait",
      "words": ["pool", "wait"],
      "title": "Pool wait",
      "scope": "storage.pool"
    },
    map {
      "key": "worker-active",
      "words": ["worker", "active"],
      "title": "Active workers",
      "scope": "jobs.worker"
    },
    map {
      "key": "ingress-bytes",
      "words": ["ingress", "bytes"],
      "title": "Ingress bytes",
      "scope": "gateway.ingress"
    }
  ]
};

declare function local:delimiter($index as xs:integer) as xs:string {
  (".", "_", "-", "/")[$index]
};

declare function local:metadata($index as xs:integer) as map(*) {
  (
    map {"instrument": "histogram", "unit": "s", "meaning": "observed duration"},
    map {"instrument": "counter", "unit": "{request}", "meaning": "completed operations"},
    map {"instrument": "gauge", "unit": "ms", "meaning": "latest sample"},
    map {"instrument": "updowncounter", "unit": "{worker}", "meaning": "active work"}
  )[$index]
};

declare function local:underscore-escape($name as xs:string) as xs:string {
  replace(replace($name, "[^a-zA-Z0-9_:]", "_"), "_+", "_")
};

let $safe-families := max((2, min((6, $families))))
let $safe-variants := max((2, min((4, $variants))))
let $safe-replicas := max((1, min((8, $replicas))))
let $safe-conflict-pct := max((0, min((100, $conflictPct))))
let $family-sequence :=
  subsequence(array:flatten(local:family-catalog()), 1, $safe-families)
let $conflicting-family-count :=
  xs:integer(round($safe-families * $safe-conflict-pct div 100))
let $catalog :=
  for $family at $family-index in $family-sequence
  for $variant-index in 1 to $safe-variants
  let $delimiter := local:delimiter($variant-index)
  let $original := string-join(array:flatten($family?words), $delimiter)
  let $has-conflict := $family-index le $conflicting-family-count
  let $metadata :=
    local:metadata(if ($has-conflict) then $variant-index else 1)
  return map {
    "family": $family?key,
    "familyTitle": $family?title,
    "scope": $family?scope || "." || $variant-index,
    "variant": $variant-index,
    "originalName": $original,
    "underscoreName": local:underscore-escape($original),
    "utf8Name": $original,
    "instrument": $metadata?instrument,
    "unit": $metadata?unit,
    "meaning": $metadata?meaning,
    "replicaSeries": $safe-replicas,
    "metadataConflict": $has-conflict
  }
let $groups :=
  for $family at $family-index in $family-sequence
  let $members := $catalog[?family = $family?key]
  let $legacy-name := $members[1]?underscoreName
  let $metadata-conflict :=
    count(distinct-values($members?instrument)) gt 1
    or count(distinct-values($members?unit)) gt 1
  return map {
    "family": $family?key,
    "title": $family?title,
    "underscoreName": $legacy-name,
    "originalNames": array {$members?originalName},
    "instruments": array {$members?instrument},
    "units": array {$members?unit},
    "sourceSeries": $safe-variants * $safe-replicas,
    "retainedSeries": $safe-replicas,
    "droppedSeries": ($safe-variants - 1) * $safe-replicas,
    "metadataConflict": $metadata-conflict,
    "diagnosis":
      if ($metadata-conflict)
      then "conflicting TYPE or UNIT metadata forces an exporter choice"
      else "matching metadata hides a semantic identity collision"
  }
let $source-series := $safe-families * $safe-variants * $safe-replicas
let $retained-series := $safe-families * $safe-replicas
let $payload := map {
  "config": map {
    "families": $safe-families,
    "variants": $safe-variants,
    "replicas": $safe-replicas,
    "conflictPct": $safe-conflict-pct
  },
  "summary": map {
    "originalMetricNames": $safe-families * $safe-variants,
    "underscoreMetricNames": $safe-families,
    "utf8MetricNames": $safe-families * $safe-variants,
    "collisionGroups": $safe-families,
    "conflictingFamilies": count($groups[?metadataConflict = true()]),
    "quietCollisionFamilies": count($groups[?metadataConflict = false()]),
    "sourceSeries": $source-series,
    "underscoreSeries": $retained-series,
    "utf8Series": $source-series,
    "droppedSeries": $source-series - $retained-series,
    "identityLossPct":
      round-half-to-even(
        (($source-series - $retained-series) div $source-series) * 100,
        1
      ),
    "fanInRatio": $safe-variants
  },
  "catalog": array {$catalog},
  "collisionGroups": array {$groups},
  "strategies": [
    map {
      "id": "underscores",
      "label": "escaping=underscores",
      "names": $safe-families,
      "series": $retained-series,
      "identityPreserved": false(),
      "note": "Every non-legacy character becomes an underscore."
    },
    map {
      "id": "allow-utf-8",
      "label": "escaping=allow-utf-8",
      "names": $safe-families * $safe-variants,
      "series": $source-series,
      "identityPreserved": true(),
      "note": "The negotiated UTF-8 path preserves each original name."
    }
  ]
}
return
  if ($selfTest = "true")
  then
    if (
      $payload?summary?originalMetricNames = 9
      and $payload?summary?underscoreMetricNames = 3
      and $payload?summary?sourceSeries = 36
      and $payload?summary?droppedSeries = 24
      and count($payload?collisionGroups?*) = 3
    )
    then "metric-name collision model self-test: ok"
    else error(xs:QName("LAB-SELF-TEST"), "default model invariants failed")
  else $payload
