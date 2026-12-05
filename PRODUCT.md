# Diin

<!-- impeccable:product-schema 1 -->

## Platform
web

## Users and purpose
Grokbot speaks its own replies to people through a device speaker. The team uses a
small browser listening tool to check whether the intended Tagalog word and a
natural, conversational reading survive synthesis.

## Stack and constraints
The device consumes a complete WAV from a Python service. The test page is static
HTML. Default and Diin always use the same Filipino Boses speaker. A reviewed
context can change the rendering sent to Boses, not the bot's displayed reply;
the voice itself is not trained. The browser never holds the provider credential.

## Evidence
The supplied corpus is written text, not pronunciation labels. The test is what
native listeners hear on the speaker, not the presence of marks on screen.
