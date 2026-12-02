# Nutshell task procedures

## Find a company, person or lead

Use supported search/read operations and retain each entity type and ID. Read the lead pipeline
and relationships before selecting its stage or associated people.

## Maintain a lead or task

Discover the API schema, preserve existing owner/pipeline values, and prepare only the requested
record, note, task or activity change. Read back the result rather than assuming a successful
HTTP response changed every field.

## Check account readiness

Authentication uses the connected account login plus its saved key through Atlas. A rejected key
needs connection repair; do not ask the model to construct Basic credentials or copy the key
into a CLI.
