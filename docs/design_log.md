# Design Log

## September 27th

Initial planning of ER diagram; weak key pairs or whatveer they are called between artists and albums as well as albums and songs?

Major entities:

- Artist
- Song (not implemented in the current physical schema)
- Album
- Genre
- Date (for release date as well as listen date)
- Listening Instance
- User (track user listening history or whatever)

Listening instance will have

- Album (linked to artist, song, genre)
- User (linked to other listening metadata)
- Listening History

For now, songs can only have 1 genre, while albums can have multiple

# Indexing

Standard Indexes (bcos of Keys) - primary and foreign keys
