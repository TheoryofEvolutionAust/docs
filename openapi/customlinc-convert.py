"""Convert the repaired CustomLinc Swagger 2.0 document to OpenAPI 3.0.0.

Matches what the repo already holds for Ibis, Tourbuilder, TransportSOA and
AccomSOA: `<name>-api.json` is the vendor's 2.0 file, `<name>-api.openapi.json`
is the 3.0 conversion, and docs.json wires the 3.0 one.

The source is narrow, which keeps this honest: every one of the 86 operations
has exactly one body parameter and one response keyed `default`, there are no
query/path/header/formData parameters, no securityDefinitions, no root
consumes/produces, no allOf/discriminator/collectionFormat, and every $ref
points at #/definitions/. So the conversion is four mechanical moves and no
guesswork:

  definitions          -> components.schemas  (and every $ref rewritten)
  parameters[in=body]  -> requestBody.content['application/json'].schema
  responses[*].schema  -> responses[*].content[<produces>].schema
  tags (root)          -> names collected from the operations themselves

⚠️ TWO THINGS THE SOURCE DOES NOT SAY, and which are therefore NOT invented here
(AGENTS.md: "Do not invent endpoints, fields, authentication flows, or
environments"):

  - NO HOST. The file carries `schemes: ["https"]` and `basePath: "/<client>"`
    but no `host`, so there is no base URL to put in `servers` and the key is
    omitted. Both facts are recorded in the introduction page instead.
  - NO REQUEST MEDIA TYPE. `consumes` is absent. 'application/json' is used
    because OpenAPI 3 requires a media type key, every body schema is a JSON
    object, and every operation's `produces` is application/json. Recorded too.
"""

import json
import re
import sys

src, out = sys.argv[1], sys.argv[2]
doc = json.load(open(src, encoding='utf-8'))
assert doc.get('swagger') == '2.0', doc.get('swagger')

METHODS = ('get', 'post', 'put', 'patch', 'delete', 'head', 'options')
REQUEST_MEDIA_TYPE = 'application/json'

# ── $ref rewrite, done on the whole document at once ───────────────────────
def reref(node):
    if isinstance(node, dict):
        return {
            k: ('#/components/schemas/' + v.split('/')[-1])
            if k == '$ref' and isinstance(v, str) and v.startswith('#/definitions/')
            else reref(v)
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [reref(v) for v in node]
    return node


doc = reref(doc)

# ── the one schema the source gets wrong ───────────────────────────────────
# /payment/initialise response property `qrCode` carries `"type": ""`, which is
# not a type in Swagger 2.0 or OpenAPI 3.0 and fails validation. The `type` key
# is REMOVED rather than guessed: a schema without one is valid and means "any",
# which is exactly what the source tells us. Guessing `string` would be putting
# words in CustomLinc's mouth about a payment field (AGENTS.md: do not invent
# fields), and the property's description survives either way, so a reader still
# learns what it is.
qr = doc['paths']['/payment/initialise']['post']['responses']['default']['schema']['properties']['qrCode']
assert qr.get('type') == '', f'expected the empty type on qrCode, found {qr.get("type")!r}'
del qr['type']
print('removed the empty `type` on /payment/initialise qrCode')

three = {'openapi': '3.0.0', 'info': doc['info']}

# ⚠️ REFUSE WHAT THIS DOES NOT HANDLE. A first pass quietly dropped the root
# `externalDocs` ("Find out more about CustomLinc") and only a prose-count check
# afterwards noticed. A converter that silently discards is worse than one that
# stops, so every root key is accounted for here by name.
HANDLED = {
    'swagger', 'info', 'paths', 'definitions',  # the conversion proper
    'basePath', 'schemes', 'host',              # deliberately not turned into servers
    'externalDocs', 'tags',                     # carried through
    'responses',                                # vestigial: empty, nothing refs it
}
unknown = set(doc) - HANDLED
assert not unknown, f'unhandled root key(s), would be lost silently: {sorted(unknown)}'

if 'externalDocs' in doc:
    three['externalDocs'] = doc['externalDocs']

# ── servers, from the vendor's own table ───────────────────────────────────
# The structured `host` field is absent, but info.description carries a table of
# regional base URLs, so these are CustomLinc's own and not invented. Two
# mechanical normalisations: trailing slashes are dropped (every path in the
# document begins with "/", and the source table is itself inconsistent — NZ
# test ends "/test/" where AU test ends "/test"), and `<supplier>` becomes the
# OpenAPI server variable `{supplier}`, which is what `basePath: /<client>` is a
# placeholder for. North America and Europe share api.customlinc.com, and
# Australia and the rest of the South Pacific share api.customlinc.com.au, so
# six entries cover the ten rows.
SUPPLIER_VAR = {
    'supplier': {
        'default': 'supplier',
        'description': 'Your supplier path segment. A CustomLinc supplier issues this with your agent API key; the API cannot be called without it.',
    }
}
three['servers'] = [
    {'url': 'https://api.customlinc.com.au/{supplier}', 'description': 'Australia and South Pacific — production', 'variables': SUPPLIER_VAR},
    {'url': 'https://api.customlinc.com.au/{supplier}/test', 'description': 'Australia and South Pacific — test', 'variables': SUPPLIER_VAR},
    {'url': 'https://api.customlinc.co.nz/{supplier}', 'description': 'New Zealand — production', 'variables': SUPPLIER_VAR},
    {'url': 'https://api.customlinc.co.nz/{supplier}/test', 'description': 'New Zealand — test', 'variables': SUPPLIER_VAR},
    {'url': 'https://api.customlinc.com/{supplier}', 'description': 'North America and Europe — production', 'variables': SUPPLIER_VAR},
    {'url': 'https://api.customlinc.com/{supplier}/test', 'description': 'North America and Europe — test', 'variables': SUPPLIER_VAR},
]

# Swagger 2.0's root `responses` holds reusable response definitions. Here it is
# `{}` and no $ref points at it, so it is dropped rather than carried over as an
# empty components.responses.
if doc.get('responses'):
    raise SystemExit('root `responses` is no longer empty — convert it to components.responses')

# Root tags: names taken verbatim from the operations, in first-seen order. No
# descriptions, because the source gives none.
seen = []
for item in doc.get('paths', {}).values():
    for method, op in item.items():
        if method in METHODS:
            for t in op.get('tags', []):
                if t not in seen:
                    seen.append(t)
if seen:
    three['tags'] = [{'name': t} for t in seen]

paths = {}
moved_bodies = 0
moved_responses = 0
for path, item in doc.get('paths', {}).items():
    new_item = {}
    for method, op in item.items():
        if method not in METHODS:
            new_item[method] = op
            continue
        produces = op.get('produces') or [REQUEST_MEDIA_TYPE]
        new_op = {}
        for key in ('tags', 'summary', 'description', 'operationId', 'externalDocs', 'deprecated'):
            if key in op:
                new_op[key] = op[key]

        rest = []
        for param in op.get('parameters', []):
            if param.get('in') != 'body':
                rest.append(param)
                continue
            body = {'content': {REQUEST_MEDIA_TYPE: {'schema': param['schema']}}}
            if param.get('description'):
                body['description'] = param['description']
            if param.get('required'):
                body['required'] = True
            new_op['requestBody'] = body
            moved_bodies += 1
        if rest:
            new_op['parameters'] = rest

        responses = {}
        for code, resp in op.get('responses', {}).items():
            new_resp = {'description': resp.get('description', '')}
            if 'schema' in resp:
                new_resp['content'] = {mt: {'schema': resp['schema']} for mt in produces}
                moved_responses += 1
            if 'headers' in resp:
                new_resp['headers'] = resp['headers']
            responses[code] = new_resp
        new_op['responses'] = responses
        new_item[method] = new_op
    paths[path] = new_item
three['paths'] = paths

if 'definitions' in doc:
    three['components'] = {'schemas': doc['definitions']}

json.dump(three, open(out, 'w', encoding='utf-8', newline='\n'), indent=2, ensure_ascii=False)
print(f'request bodies moved : {moved_bodies}')
print(f'response schemas moved: {moved_responses}')
print(f'tags                  : {len(seen)} -> {seen}')
print(f'schemas               : {len(three.get("components", {}).get("schemas", {}))}')
print('servers               :', len(three['servers']), 'from the vendor base-URL table')
print('wrote', out)
