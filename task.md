. Project Overview
1.1 Objective
Develop a Python script that loads all Magic: The Gathering cards from the Scryfall API into an Elasticsearch index. The script must handle all card layouts appropriately, with special processing for multiface cards (cards with card_faces array).

1.2 Key Requirements
Load all cards regardless of layout type

Handle multiface cards correctly (merge card_faces into single document)

Non-multiface cards are indexed as-is (no transformation)

Critical Requirement: Both single-faced and multiface cards must use the same field names in the Elasticsearch index (e.g., name field contains either the single name or the combined name)

Support idempotent reloads (no duplicates)

Use environment variables for Elasticsearch connection

Stream large files efficiently

Provide detailed logging and statistics

1.3 Success Criteria
All cards from Scryfall are successfully indexed

Single-faced cards have name, mana_cost, type_line, oracle_text fields with their original values

Multiface cards have name, mana_cost, type_line, oracle_text fields with combined values using " // " delimiter

All cards use identical field names regardless of being single or multiface

No duplicate documents in Elasticsearch

Memory usage stays under 200 MB

Script handles errors gracefully with retries

2. Data Source
2.1 Scryfall Bulk Data API
Property	Value
Endpoint	GET https://api.scryfall.com/bulk-data
Target File	Type "default_cards" - contains all cards
File Size	~520 MB compressed (gzip), ~2.34 GB uncompressed
Format	NDJSON (Newline Delimited JSON)
Encoding	UTF-8
2.2 Data Structure
Each line in the NDJSON file represents one card object. The script processes the file sequentially without loading the entire file into memory.

2.3 Update Frequency
Bulk data is updated daily by Scryfall

Recommended script execution: weekly or after new set releases

Full reload is idempotent (replaces existing documents)

3. Card Layout Types
3.1 Complete List of Scryfall Layouts
Layout Type	Has card_faces?	Processing Rule
normal	❌ No	Index as-is (no transformation)
split	✅ Yes	Combine faces into standard fields
flip	✅ Yes	Combine faces into standard fields
transform	✅ Yes	Combine faces into standard fields
modal_dfc	✅ Yes	Combine faces into standard fields
meld	✅ Yes	Combine faces into standard fields
double_faced_token	✅ Yes	Combine faces into standard fields
leveler	❌ No	Index as-is (no transformation)
saga	❌ No	Index as-is (no transformation)
adventure	❌ No*	Index as-is (no transformation)
mutate	❌ No	Index as-is (no transformation)
prototype	❌ No	Index as-is (no transformation)
rebalanced	❌ No	Index as-is (no transformation)
planar	❌ No	Index as-is (no transformation)
scheme	❌ No	Index as-is (no transformation)
vanguard	❌ No	Index as-is (no transformation)
token	❌ No	Index as-is (no transformation)
emblem	❌ No	Index as-is (no transformation)
augment	❌ No	Index as-is (no transformation)
host	❌ No	Index as-is (no transformation)
art_series	❌ No	Index as-is (no transformation)
battle	❌ No	Index as-is (no transformation)
case	❌ No	Index as-is (no transformation)
class	❌ No	Index as-is (no transformation)
Important: Adventure cards may have card_faces in some API representations, but the standard data model uses a single object with an adventure sub-object. The script only checks for the existence of the card_faces array to determine if transformation is needed.

4. Card Processing Logic
4.1 Critical Design Decision: Unified Field Names
All cards, regardless of type (single-faced or multiface), must use the same field names in Elasticsearch.

For example:

Single-faced card: name = "Lightning Bolt"

Multiface card: name = "Delver of Secrets // Insectile Aberration"

This ensures consistent querying, filtering, and searching across all cards without special cases for field names.

4.2 Decision Flow
text
For each card object in NDJSON:
│
├─ Does the card have a "card_faces" array?
│  │
│  ├─ YES → This is a multiface card
│  │   ├─ Extract all faces from card_faces
│  │   ├─ Combine applicable fields using " // " delimiter
│  │   ├─ **Replace** the standard fields with combined values:
│  │   │   ├─ name → combined_name
│  │   │   ├─ mana_cost → combined_mana_cost
│  │   │   ├─ type_line → combined_type_line
│  │   │   ├─ oracle_text → combined_oracle_text
│  │   │   ├─ power → combined_power (if present)
│  │   │   ├─ toughness → combined_toughness (if present)
│  │   │   └─ loyalty → combined_loyalty (if present)
│  │   ├─ Preserve original card_faces array for detailed access
│  │   ├─ **Add a flag:** is_multiface = true
│  │   └─ Index transformed document
│  │
│  └─ NO → This is a single-faced card
│      ├─ Keep all fields as-is
│      ├─ **Add a flag:** is_multiface = false
│      └─ Index document without transformation
│
└─ Determine document ID:
    ├─ Prefer: oracle_id (ensures deduplication)
    └─ Fallback: id (if oracle_id is missing)
4.3 Field Mapping: Single-Faced vs Multiface
Field Name	Single-Faced Card (No card_faces)	Multiface Card (Has card_faces)
name	Original name	Combined: "Face1 // Face2"
mana_cost	Original mana cost	Combined: "{U} // "
type_line	Original type line	Combined: "Creature — Human Wizard // Creature — Human Insect"
oracle_text	Original oracle text	Combined: "At the beginning... // Flying"
power	Original power or null	Combined: "1 // 3" or null
toughness	Original toughness or null	Combined: "1 // 2" or null
loyalty	Original loyalty or null	Combined: "3 // 4" or null
card_faces	Not present	Original array preserved
is_multiface	false	true
4.4 Combination Rules
For cards with card_faces, the following fields are combined from each face:

Field	Combined Using	Notes
name	" // "	Always combined, replaces original
mana_cost	" // "	Always combined, replaces original
type_line	" // "	Always combined, replaces original
oracle_text	" // "	Always combined, replaces original
power	" // "	Only if present, replaces original
toughness	" // "	Only if present, replaces original
loyalty	" // "	Only if present, replaces original
Combination Rules:

Values from each face are joined with " // " (space, double slash, space)

If a face does not have a field, it is omitted from the combined string

If no face has a field, the field is set to null (not empty string)

4.5 Processing Examples
Example 1: Normal (Single-Faced) Card - No Transformation
Input:

json
{
  "id": "abc-456",
  "oracle_id": "xyz-789",
  "layout": "normal",
  "name": "Lightning Bolt",
  "mana_cost": "{R}",
  "type_line": "Instant",
  "oracle_text": "Lightning Bolt deals 3 damage to any target.",
  "power": null,
  "toughness": null
}
Output (stored in ES):

json
{
  "id": "abc-456",
  "oracle_id": "xyz-789",
  "layout": "normal",
  "name": "Lightning Bolt",
  "mana_cost": "{R}",
  "type_line": "Instant",
  "oracle_text": "Lightning Bolt deals 3 damage to any target.",
  "power": null,
  "toughness": null,
  "is_multiface": false
}
No transformation applied - all fields use standard names.

Example 2: Multiface Card - Standard Fields Replaced with Combined Values
Input:

json
{
  "id": "abc-123",
  "oracle_id": "xyz-456",
  "layout": "transform",
  "card_faces": [
    {
      "name": "Delver of Secrets",
      "mana_cost": "{U}",
      "type_line": "Creature — Human Wizard",
      "oracle_text": "At the beginning of your upkeep, look at the top card of your library...",
      "power": "1",
      "toughness": "1"
    },
    {
      "name": "Insectile Aberration",
      "mana_cost": "",
      "type_line": "Creature — Human Insect",
      "oracle_text": "Flying",
      "power": "3",
      "toughness": "2"
    }
  ]
}
Output (stored in ES):

json
{
  "id": "abc-123",
  "oracle_id": "xyz-456",
  "layout": "transform",
  "name": "Delver of Secrets // Insectile Aberration",
  "mana_cost": "{U} // ",
  "type_line": "Creature — Human Wizard // Creature — Human Insect",
  "oracle_text": "At the beginning of your upkeep, look at the top card of your library... // Flying",
  "power": "1 // 3",
  "toughness": "1 // 2",
  "card_faces": [
    // Original array preserved exactly as received
    { "name": "Delver of Secrets", "mana_cost": "{U}", ... },
    { "name": "Insectile Aberration", "mana_cost": "", ... }
  ],
  "is_multiface": true
}
Transformation applied: Standard fields are replaced with combined values. Original card_faces array is preserved.

Example 3: Adventure Card - No Transformation
Input:

json
{
  "id": "abc-789",
  "oracle_id": "xyz-000",
  "layout": "adventure",
  "name": "Brazen Borrower",
  "mana_cost": "{1}{U}{U}",
  "type_line": "Creature — Faerie Rogue",
  "oracle_text": "Flash\nFlying\nBrazen Borrower can't be blocked.",
  "power": "3",
  "toughness": "1",
  "adventure": {
    "id": "abc-789-adventure",
    "name": "Petty Theft",
    "mana_cost": "{1}{U}",
    "type_line": "Instant — Adventure",
    "oracle_text": "Return target nonland permanent an opponent controls to its owner's hand."
  }
}
Output (stored in ES):

json
{
  "id": "abc-789",
  "oracle_id": "xyz-000",
  "layout": "adventure",
  "name": "Brazen Borrower",
  "mana_cost": "{1}{U}{U}",
  "type_line": "Creature — Faerie Rogue",
  "oracle_text": "Flash\nFlying\nBrazen Borrower can't be blocked.",
  "power": "3",
  "toughness": "1",
  "adventure": {
    "id": "abc-789-adventure",
    "name": "Petty Theft",
    "mana_cost": "{1}{U}",
    "type_line": "Instant — Adventure",
    "oracle_text": "Return target nonland permanent an opponent controls to its owner's hand."
  },
  "is_multiface": false
}
No transformation applied - despite having an "adventure" sub-object, this card has no card_faces array. All fields use standard names.

5. Technical Requirements
5.1 Environment Variables
All configuration must be loaded from environment variables. Create a .env file:

bash
# ============ ELASTICSEARCH CONNECTION ============
# Required - Elasticsearch hosts (comma-separated)
ELASTICSEARCH_HOSTS=http://localhost:9200,http://localhost:9201

# Optional - Authentication
ELASTICSEARCH_USERNAME=elastic
ELASTICSEARCH_PASSWORD=changeme

# Optional - SSL/TLS Settings
ELASTICSEARCH_USE_SSL=False
ELASTICSEARCH_VERIFY_CERTS=True
ELASTICSEARCH_CA_CERTS=/path/to/ca.crt

# Required - Index name
ELASTICSEARCH_INDEX=mtg_cards

# ============ SCRYFALL API SETTINGS ============
# Optional - Download timeout in seconds (default: 600)
SCRYFALL_DOWNLOAD_TIMEOUT=600

# Optional - Retry attempts for API calls (default: 3)
SCRYFALL_MAX_RETRIES=3

# ============ PROCESSING SETTINGS ============
# Optional - Number of documents per bulk request (default: 1000)
BATCH_SIZE=1000

# Optional - Retry attempts for Elasticsearch operations (default: 3)
MAX_RETRIES=3

# Optional - Logging level (DEBUG, INFO, WARNING, ERROR) (default: INFO)
LOG_LEVEL=INFO
5.2 Elasticsearch Requirements
Setting	Value
Minimum Version	7.x or 8.x
Recommended Version	8.10+
Index Name	mtg_cards (configurable)
Document ID	oracle_id (preferred) or id (fallback)
5.3 Index Mapping
Critical: The mapping must support the same fields for both single-faced and multiface cards.

Field	Type	Description
id	keyword	Scryfall card ID
oracle_id	keyword	Used as document ID
name	text + keyword	Single name or combined name
mana_cost	keyword	Single cost or combined cost
type_line	text	Single type or combined type
oracle_text	text	Single text or combined text
power	keyword	Single power or combined power (may be null)
toughness	keyword	Single toughness or combined toughness (may be null)
loyalty	keyword	Single loyalty or combined loyalty (may be null)
is_multiface	boolean	true for multiface cards, false for single-faced cards
card_faces	nested	Only for multiface cards - original face data
cmc	float	Converted mana cost
colors	keyword	Array of colors
color_identity	keyword	Array of color identity
keywords	keyword	Array of keywords
set	keyword	Set code
set_name	text	Full set name
rarity	keyword	Rarity
layout	keyword	Card layout type
artist	text	Artist name
flavor_text	text	Flavor text
prices	object	Price data
adventure	object	Adventure sub-object (if applicable)
all_parts	object	Related card parts (meld, etc.)
Important Notes:

The name field must contain either the single name or the combined name

The card_faces field is only present for multiface cards (nested type)

The is_multiface flag allows filtering cards by type

No separate fields like combined_name or single_name - all cards use the same field names

6. Processing Pipeline
6.1 Step-by-Step Flow
text
┌─────────────────────────────────────────────────────────────────────┐
│ Step 1: Fetch Bulk Data URL                                        │
│ - GET https://api.scryfall.com/bulk-data                          │
│ - Parse response to find type="default_cards"                     │
│ - Extract download_uri from matching item                         │
└─────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────────┐
│ Step 2: Download File                                             │
│ - GET download_uri with stream=True                               │
│ - Handle gzip compression transparently                           │
│ - Process without saving to disk                                  │
└─────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────────┐
│ Step 3: Process Each Line (NDJSON)                                │
│ ┌───────────────────────────────────────────────────────────────┐ │
│ │ For each line:                                               │ │
│ │ 1. Parse JSON                                                │ │
│ │ 2. Check if card_faces exists and is non-empty              │ │
│ │    ├─ YES → Replace standard fields with combined values    │ │
│ │    │        Add is_multiface = true                         │ │
│ │    │        Preserve card_faces array                       │ │
│ │    └─ NO → Keep all fields as-is                            │ │
│ │             Add is_multiface = false                        │ │
│ │ 3. Determine document ID (oracle_id or id)                  │ │
│ │ 4. Add to batch                                             │ │
│ └───────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
┌─────────────────────────────────────────────────────────────────────┐
│ Step 4: Bulk Index to Elasticsearch                               │
│ - When batch reaches BATCH_SIZE (default 1000):                  │
│   - Send bulk request to ES                                      │
│   - Retry on failure (up to MAX_RETRIES)                        │
│   - Log success/error counts                                    │
│ - Flush remaining on completion                                 │
└─────────────────────────────────────────────────────────────────────┘
6.2 Error Handling Strategy
Error Type	Handling
Network Timeout	Retry with exponential backoff (1s, 2s, 4s)
API Rate Limiting	Wait 60s and retry (Scryfall returns 429 status)
Malformed JSON	Log error, skip line, continue processing
Elasticsearch Errors	Retry individual batch up to 3 times
Partial Batch Failure	Log errors, continue with remaining documents
7. Deduplication Strategy
7.1 Document ID Selection
Cards are uniquely identified using:

Primary: oracle_id - Stable identifier for a card's game mechanics

Fallback: id - Scryfall's internal ID (for tokens, emblems, etc.)

7.2 Idempotent Updates
Using oracle_id as the document ID ensures that re-running the script updates existing documents rather than creating duplicates

If a card has the same oracle_id but appears in multiple sets, the latest processed version will replace the previous one

To keep all printings, use id as the document ID instead (configurable option)

7.3 Duplicate Prevention Flow
text
Process card → Get oracle_id → Use as ES document ID
                                     │
                                     ▼
                            ES document with same ID?
                            ┌───────┴───────┐
                            │               │
                           YES              NO
                            │               │
                            ▼               ▼
                     Update document    Create new
                     (overwrite)        document
8. Performance Considerations
8.1 Memory Management
Component	Memory Usage
NDJSON Streaming	Minimal (line-by-line processing)
Batch Buffer	~1000 documents × ~2KB = ~2MB
Elasticsearch Client	~50MB
Total Memory	< 200 MB
8.2 Performance Targets
Metric	Target
Processing Speed	100-200 cards/second
Total Processing Time	< 5 minutes for full dataset
Memory Usage	< 200 MB
CPU Usage	Moderate (JSON parsing, gzip decompression)
8.3 Optimization Techniques
Streaming: Process file line-by-line without loading entire file

Bulk Indexing: Batch documents for Elasticsearch operations

Gzip Decompression: Stream decompression without writing to disk

Connection Pooling: Reuse Elasticsearch connections

Asynchronous Processing: Optional for further performance gains

9. Logging and Monitoring
9.1 Log Levels
Level	Use Case
DEBUG	Detailed card processing info (line-by-line)
INFO	Progress updates, batch completions, statistics
WARNING	Non-critical issues (missing fields, network retries)
ERROR	Failed operations, corrupted data
9.2 Key Metrics to Track
Metric	Description
total_processed	Total number of cards processed
singleface_count	Number of single-faced cards
multiface_count	Number of multiface cards transformed
errors_count	Number of failed operations
batches_successful	Number of successful bulk operations
batches_failed	Number of failed batch operations
9.3 Sample Log Output
text
2026-06-17 10:00:01 INFO - Starting MTG card indexer...
2026-06-17 10:00:02 INFO - Connected to Elasticsearch: http://localhost:9200
2026-06-17 10:00:03 INFO - Found bulk data: Default Cards (2457654321 bytes)
2026-06-17 10:00:04 INFO - Downloading from: https://data.scryfall.io/...
2026-06-17 10:00:15 INFO - Indexed 1000 documents (batch of 1000)
2026-06-17 10:00:28 INFO - Indexed 1000 documents (batch of 1000)
2026-06-17 10:01:45 INFO - Indexed 500 documents (batch of 500) - Final flush
2026-06-17 10:01:46 INFO - ==================================================
2026-06-17 10:01:46 INFO - Indexing complete!
2026-06-17 10:01:46 INFO - Total processed: 25674
2026-06-17 10:01:46 INFO -   - Single-faced cards: 21123
2026-06-17 10:01:46 INFO -   - Multiface cards: 4551
2026-06-17 10:01:46 INFO - Errors: 0
2026-06-17 10:01:46 INFO - ==================================================
10. Edge Cases and Special Handling
10.1 Cards with Missing Fields
If a face lacks a field (e.g., no power), it's omitted from the combined string

If all faces lack a field, the field is set to null

Example: Planeswalker with no power/toughness

json
{
  "power": null,
  "toughness": null
}
10.2 Cards with Empty Strings
Empty strings in faces are treated as valid values (e.g., "mana_cost": "")

Result: " {U} // " (empty face produces empty segment)

10.3 Cards with Multiple Faces (>2)
All faces are combined in order

Result: "Face1 // Face2 // Face3"

Example: Meld cards with 3 components

10.4 Cards with Null Values
null fields in faces are treated as "field not present"

They do not produce empty segments in combined strings

10.5 Special Character Handling
The " // " delimiter is safe for all card text

No escaping of special characters needed

Unicode characters (mana symbols, em-dashes) are preserved

10.6 Large Oracle Text
Some cards have very long oracle text (e.g., comprehensive rule text)

Combined text may exceed Elasticsearch ignore_above limits (32766 bytes for keyword fields)

Use text type for oracle text fields to avoid truncation

10.7 Card with No Faces (Empty card_faces)
If card_faces exists but is an empty array, treat as single-faced

Add is_multiface: false

Do not transform

11. Dependencies
11.1 Python Packages
Package	Version	Purpose
elasticsearch	>=8.10.0, <9.0.0	Elasticsearch client
requests	>=2.31.0	HTTP client for Scryfall API
python-dotenv	>=1.0.0	Environment variable loading
tenacity	>=8.2.0	Retry logic with exponential backoff
11.2 Python Version
Required: Python 3.9 or higher

11.3 System Requirements
Memory: Minimum 512 MB RAM (1 GB recommended)

Disk: None required (streaming processing)

Network: Internet access to Scryfall API

Elasticsearch: Running instance accessible from script

12. Installation and Usage
12.1 Setup Instructions
bash
# 1. Clone or create project directory
mkdir mtg-elasticsearch-indexer
cd mtg-elasticsearch-indexer

# 2. Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env with your Elasticsearch credentials
12.2 Requirements File (requirements.txt)
text
elasticsearch>=8.10.0,<9.0.0
requests>=2.31.0
python-dotenv>=1.0.0
tenacity>=8.2.0
12.3 Running the Script
bash
# Standard run
python indexer.py

# With debug logging
LOG_LEVEL=DEBUG python indexer.py

# Custom Elasticsearch index
ELASTICSEARCH_INDEX=mtg_cards_test python indexer.py
12.4 Cron Job Setup (Optional)
bash
# Run weekly on Sunday at 2:00 AM
0 2 * * 0 cd /path/to/project && . venv/bin/activate && python indexer.py >> logs/indexer.log 2>&1
13. Acceptance Criteria
#	Criteria	Status
1	Script successfully downloads "Default Cards" from Scryfall	☐
2	All cards are loaded into Elasticsearch	☐
3	Normal cards are indexed without modification	☐
4	Multiface cards have standard fields replaced with combined values using " // " delimiter	☐
5	All cards use identical field names (name, mana_cost, type_line, oracle_text, etc.)	☐
6	Adventure cards are indexed as-is (no transformation)	☐
7	All other layouts are indexed as-is (no transformation)	☐
8	Original card_faces array is preserved for multiface cards	☐
9	is_multiface flag is added to all cards (true for multiface, false for single-faced)	☐
10	Idempotent: re-running doesn't create duplicates	☐
11	Memory usage stays under 200 MB during processing	☐
12	Environment variables are used for all connections	☐
13	Failed documents are retried up to 3 times	☐
14	Script handles gzip compression transparently	☐
15	Logging shows progress and statistics	☐
16	Error handling for malformed JSON lines	☐
17	Document ID uses oracle_id (preferred) or id (fallback)	☐
18	Script runs without errors on full dataset	☐
14. Future Enhancements (Optional)
14.1 Incremental Updates
Store last run timestamp in Elasticsearch

Check bulk data updated_at field

Only process new or changed cards since last run

14.2 Multi-Index Support
Index by set: mtg_cards_set_{set_code}

Index by format: mtg_cards_standard, mtg_cards_modern, etc.

Index by legality: mtg_cards_legal_commander, etc.

14.3 Custom Search Features
Add custom analyzers for MTG-specific search

Support for mana symbol search

Fuzzy matching for card names

Set and rarity filters

14.4 Price Data Updates
Separate indexing for price data (since bulk data prices are stale)

Use Scryfall's /cards/search endpoint for fresh prices

Schedule price updates more frequently (daily)

14.5 Dead Letter Queue
Store failed documents for manual review

Allow reprocessing of failed documents

14.6 Parallel Processing
Process multiple chunks concurrently

Use multiprocessing for faster indexing

Maintain order if required

14.7 Webhook Notifications
Send completion notifications

Alert on errors

Integration with Slack, Discord, or email

15. Troubleshooting Guide
15.1 Common Issues and Solutions
Issue	Likely Cause	Solution
Connection refused to Elasticsearch	ES not running or wrong host	Check ELASTICSEARCH_HOSTS and start ES
Authentication failed	Wrong credentials	Verify ELASTICSEARCH_USERNAME and PASSWORD
Download timeout	Slow network or large file	Increase SCRYFALL_DOWNLOAD_TIMEOUT
Memory error	Batch size too large	Reduce BATCH_SIZE
Duplicate documents	Wrong document ID	Check if using oracle_id or id
Index missing	Mapping not created	ES will auto-create index on first insert
SSL certificate error	Self-signed cert	Set ELASTICSEARCH_VERIFY_CERTS=False
Rate limiting from Scryfall	Too many requests	Increase delay between requests
Missing card_faces for multiface	API response changed	Verify Scryfall API documentation
Combined name too long	Many faces or long names	Check Elasticsearch field limits
15.2 Debugging Steps
Check Elasticsearch Status:

bash
curl -X GET "localhost:9200/_cluster/health"
Test Elasticsearch Connection:

bash
curl -X GET "localhost:9200/mtg_cards/_count"
Test Scryfall API:

bash
curl -X GET "https://api.scryfall.com/bulk-data"
Check Logs:

bash
tail -f logs/indexer.log
Verify Document Count:

bash
curl -X GET "localhost:9200/mtg_cards/_count"
Sample Query for Multiface Cards:

bash
curl -X GET "localhost:9200/mtg_cards/_search" -H 'Content-Type: application/json' -d'
{
  "query": {
    "term": { "is_multiface": true }
  },
  "size": 5
}'
16. References
16.1 Official Documentation
Scryfall Bulk Data API

Scryfall Card Object

Scryfall Card Layouts

Elasticsearch Python Client

Elasticsearch Bulk API

16.2 Community Resources
Scryfall API Discord

Elasticsearch Community Forums

16.3 Related Issues
Multiface Card Handling Discussion

Scryfall Bulk Data Issues

17. Appendices
Appendix A: Sample Environment File (.env.example)
bash
# Elasticsearch Connection
ELASTICSEARCH_HOSTS=http://localhost:9200
ELASTICSEARCH_USERNAME=elastic
ELASTICSEARCH_PASSWORD=changeme
ELASTICSEARCH_INDEX=mtg_cards
ELASTICSEARCH_USE_SSL=False
ELASTICSEARCH_VERIFY_CERTS=True
# ELASTICSEARCH_CA_CERTS=/path/to/ca.crt

# Scryfall Settings
SCRYFALL_DOWNLOAD_TIMEOUT=600
SCRYFALL_MAX_RETRIES=3

# Processing Settings
BATCH_SIZE=1000
MAX_RETRIES=3
LOG_LEVEL=INFO
Appendix B: Sample Index Mapping
json
{
  "mappings": {
    "properties": {
      "id": { "type": "keyword" },
      "oracle_id": { "type": "keyword" },
      "name": { 
        "type": "text",
        "fields": {
          "keyword": { "type": "keyword" }
        }
      },
      "mana_cost": { "type": "keyword" },
      "type_line": { "type": "text" },
      "oracle_text": { "type": "text" },
      "power": { "type": "keyword" },
      "toughness": { "type": "keyword" },
      "loyalty": { "type": "keyword" },
      "cmc": { "type": "float" },
      "colors": { "type": "keyword" },
      "color_identity": { "type": "keyword" },
      "keywords": { "type": "keyword" },
      "set": { "type": "keyword" },
      "set_name": { "type": "text" },
      "rarity": { "type": "keyword" },
      "layout": { "type": "keyword" },
      "artist": { "type": "text" },
      "flavor_text": { "type": "text" },
      "is_multiface": { "type": "boolean" },
      "card_faces": {
        "type": "nested",
        "properties": {
          "name": { "type": "text" },
          "mana_cost": { "type": "keyword" },
          "type_line": { "type": "text" },
          "oracle_text": { "type": "text" },
          "power": { "type": "keyword" },
          "toughness": { "type": "keyword" },
          "loyalty": { "type": "keyword" }
        }
      },
      "prices": {
        "properties": {
          "usd": { "type": "keyword" },
          "usd_foil": { "type": "keyword" },
          "eur": { "type": "keyword" }
        }
      },
      "adventure": {
        "type": "object",
        "properties": {
          "id": { "type": "keyword" },
          "name": { "type": "text" },
          "mana_cost": { "type": "keyword" },
          "type_line": { "type": "text" },
          "oracle_text": { "type": "text" }
        }
      },
      "all_parts": {
        "type": "nested",
        "properties": {
          "id": { "type": "keyword" },
          "name": { "type": "text" },
          "uri": { "type": "keyword" },
          "component": { "type": "keyword" }
        }
      }
    }
  }
}
Appendix C: Elasticsearch Query Examples
Search all cards by name (works for both single and multiface):

bash
curl -X GET "localhost:9200/mtg_cards/_search" -H 'Content-Type: application/json' -d'
{
  "query": {
    "match": {
      "name": "Lightning Bolt"
    }
  }
}'
Search only multiface cards:

bash
curl -X GET "localhost:9200/mtg_cards/_search" -H 'Content-Type: application/json' -d'
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "is_multiface": true } }
      ]
    }
  }
}'
Search within combined name for multiface cards:

bash
curl -X GET "localhost:9200/mtg_cards/_search" -H 'Content-Type: application/json' -d'
{
  "query": {
    "bool": {
      "must": [
        { "match": { "name": "Delver Insectile" } },
        { "term": { "is_multiface": true } }
      ]
    }
  }
}'
Filter by set and rarity (works for all cards):

bash
curl -X GET "localhost:9200/mtg_cards/_search" -H 'Content-Type: application/json' -d'
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "set": "m10" } },
        { "term": { "rarity": "rare" } }
      ]
    }
  }
}'
Count multiface vs single-faced cards:

bash
curl -X GET "localhost:9200/mtg_cards/_search" -H 'Content-Type: application/json' -d'
{
  "size": 0,
  "aggs": {
    "card_types": {
      "terms": {
        "field": "is_multiface"
      }
    }
  }
}'
Search cards by mana cost (handles both single and combined costs):

bash
curl -X GET "localhost:9200/mtg_cards/_search" -H 'Content-Type: application/json' -d'
{
  "query": {
    "match": {
      "mana_cost": "{U}"
    }
  }
}'