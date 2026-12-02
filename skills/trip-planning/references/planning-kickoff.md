# Start a substantial trip plan

- Use this guide when the user wants to plan a trip with several decisions. A single booking belongs to its booking skill.

## Choose the conversation

Atlas can't do this step yet: opening a new chat
- Keep the trip in this chat; Atlas can't open a dedicated trip chat.

## Build the brief from relevant context

- In a private conversation, start with the request, relevant history and known preferences, and check the connected calendars for fixed dates and existing travel.

- If mail is connected, search narrowly for relevant confirmations with `SearchEmailThreads` and read them with `ReadEmailThread`. Never pause a plan or ask for a mail connection just to personalize it.

- Look for recent, repeated choices by this traveler, such as airlines and airports for flights, room type, location and stated likes for stays, or the company, car class and insurance choice for rental cars. A seat or room assigned by availability, or a booking made for someone else, is not the user's preference.

- Keep context scoped to the trip. A temporary location does not replace the user's home, and a preference seen in one city or travel party carries to another only when the user stated it generally or confirms it.

- Do not expose unrelated mail or identifiers found during this research.

- Summarize the facts, likely preferences and open choices, ask the user to correct any inferred default that matters, give the user a plausible direction to react to, and ask about the few gaps that matter. Access to an account does not authorize bookings or spending.

## Show places clearly

- Resolve each recommended destination, neighborhood, hotel, restaurant or attraction before choosing a photo. Use Place Discovery to check locations, and read the `image-search` skill before searching for images. A provider's current photos or seat views can be more useful than a generic image.

- Put one representative photo beside its matching option. For an image-search result, choose the image URL and keep its source page as the `image-search` skill describes, and copy the URL exactly. Never render a non-HTTP thumbnail, an internal handle or a candidate reference.
- Atlas's chat shows a web picture as a link, so link the photo's source page; a photo for a file is downloaded with `FetchPageFile` and published with `PublishFile` on a MEDIA: line.

- Use real photos of real places. Do not generate a substitute, guess a CDN URL or reuse one photo for several options, and omit the photo when no verified image can be shown.

- A photo conveys the place but proves nothing about current hours, availability, price or condition.

- Use a map when geography helps the choice.
