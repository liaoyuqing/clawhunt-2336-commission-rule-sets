# Vendored Swagger UI

`swagger-ui-bundle.js` and `swagger-ui.css` are copied verbatim from
`swagger-ui-dist` 5.17.14 (npm, https://github.com/swagger-api/swagger-ui),
licensed under the Apache License 2.0.

They are vendored so that the generated API documentation page renders on a host
with no outbound internet access, which is the deployment requirement of this
project. No third-party SDK that ships data off the machine is involved: the two
files are static assets served by this application itself.

Upstream license text: https://github.com/swagger-api/swagger-ui/blob/master/LICENSE
