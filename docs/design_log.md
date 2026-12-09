# Design Log

## September 27th

Initial planning of the ER diagram, including whether artist-album and album-song relationships need weak entities or bridge tables.

Major entities:

- Artist
- Song (not implemented in the current physical schema)
- Album
- Genre
- Date (for release date as well as listen date)
- Listening Instance
- User (tracks listening history)

Listening instance will have

- Album (linked to artist, song, genre)
- User (linked to other listening metadata)
- Listening History

For now, songs can only have 1 genre, while albums can have multiple

# Indexing

Standard indexes (from keys): primary and foreign keys
