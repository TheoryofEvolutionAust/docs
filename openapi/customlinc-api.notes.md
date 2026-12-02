# CustomLinc — provenance and conversion notes

Two files, matching the pattern used for Ibis, Tourbuilder, TransportSOA and AccomSOA:

| File | What it is |
| --- | --- |
| `customlinc-api.json` | CustomLinc's own Swagger 2.0 document, version `2020.07.17`, repaired **only** as far as needed to be parseable JSON. |
| `customlinc-api.openapi.json` | The OpenAPI 3.0.0 conversion. This is the one `docs.json` wires into navigation. |
| `customlinc-convert.py` | The conversion, so it can be re-run when CustomLinc ships a new version. |

**Nothing has been added to the API's content.** No endpoint, field, status code, error
response or auth scheme has been invented. The facts CustomLinc states in prose but not in
structure — the error shape, the session model, the rate limits — live in
`api-reference/customlinc/introduction.mdx` instead, where they are visibly editorial.

## The file did not parse as JSON

Four defects in the document as supplied, all consistent with hand-editing. The first three
stop `JSON.parse`; the fourth stops OpenAPI validation.

1. **Raw tabs inside `info.description`** — five of them, used as bullet indentation after a
   literal `\n*`. JSON forbids any control character inside a string. Escaped to `\t`.
2. **A literal newline inside a string** — the `security/createuser` description runs across
   two physical lines. Escaped to `\n`.
3. **A bare, unquoted value** — `"example":	0 (RequestType_All),` on the `requestType`
   property of `/vehicle/vehicles`. Not JSON at all.

   This one needed a decision, because `RequestType_All` appears **nowhere else in the
   document** and the property's type is `integer`, so keeping the label as the example value
   would make the example type-invalid. The example became `0` and the label was folded into
   that property's own description, where nothing is lost. It is the only place where text
   was moved rather than escaped.
4. **`"type": ""`** on the `qrCode` property of the `/payment/initialise` response. Not a
   type in Swagger 2.0 or OpenAPI 3.0, and it fails `mint openapi-check`.

   Fixed in the **converted** file only, by *removing* the `type` key: a schema without one
   is valid and means "any", which is exactly what the source tells us. Guessing `string`
   would be putting words in CustomLinc's mouth about a payment field. The property's
   description survives either way. The raw file keeps the empty type, because it parses as
   JSON and the raw file's job is to be the vendor's document.

## The conversion

The source is narrow, which keeps the conversion mechanical. All 86 operations have exactly
one body parameter and one response keyed `default`; there are no query, path, header or
formData parameters, no `securityDefinitions`, no root `consumes`/`produces`, no
`allOf`/`discriminator`/`collectionFormat`, and every `$ref` points at `#/definitions/`.

| Swagger 2.0 | OpenAPI 3.0.0 |
| --- | --- |
| `definitions` | `components.schemas`, with every `$ref` rewritten |
| `parameters[in=body]` | `requestBody.content['application/json'].schema` |
| `responses[*].schema` | `responses[*].content[<produces>].schema` |
| operation `tags` | root `tags`, names only — the source gives no descriptions |
| `externalDocs` | carried through unchanged |
| root `responses` | dropped: it is `{}` and nothing `$ref`s it |

Two judgements worth knowing about:

- **`servers` comes from the prose, not the structure.** The `host` field is absent, but
  `info.description` carries a table of regional base URLs, so the six entries are
  CustomLinc's own. Trailing slashes are dropped, because every path in the document begins
  with `/` and the source table is itself inconsistent (NZ test ends `/test/` where AU test
  ends `/test`). `<supplier>` becomes the OpenAPI server variable `{supplier}`, which is what
  `basePath: /<client>` was a placeholder for.
- **`application/json` is assumed for request bodies.** `consumes` is absent, OpenAPI 3
  requires a media type key, every body schema is a JSON object, and every operation's
  `produces` is `application/json`.

## Re-running it

```bash
python openapi/customlinc-convert.py openapi/customlinc-api.json openapi/customlinc-api.openapi.json
mint openapi-check openapi/customlinc-api.openapi.json
```

The script **refuses rather than drops**: it asserts that every root key of the source is one
it knows how to handle. A first pass silently lost the root `externalDocs` and only a
prose-count comparison afterwards noticed, which is why that assertion is there. If CustomLinc
ships a version using something new — security definitions, real status codes, query
parameters — the script stops and says so instead of quietly producing a thinner document.

A new version is also likely to arrive with its own hand-editing damage. Repair it in
`customlinc-api.json`, record what you did here, and re-run.
