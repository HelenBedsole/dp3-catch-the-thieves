# DP3: Catch the Thieves

## Project Overview

This project implements a real-time data pipeline for detecting fraudulent credit card transactions. Transaction events are received through a WebSocket connection, streamed through Kafka using Redpanda, and processed by fraud detectors that maintain transaction history in Redis. Detected fraud cases are submitted to the grading server through a separate alert sender.

The implementation detects three fraud patterns: impossible travel, card testing, and test then cash-out.

## System Architecture

```text
WebSocket Stream
       |
    Producer
       |
 Kafka: swipes
       |
    Consumer <--> Redis
       |
 Kafka: fraud-alerts
       |
  Alert Sender
       |
  Grading Server
```

The note parser independently consumes messages from the `swipes` topic and stores parsed cardholder notes in Redis.

## Repository Structure

```text
dp3-catch-the-thieves/
├── consumer/
│   ├── main.py
│   ├── alerts.py
│   ├── notes.py
│   ├── card_testing.py
│   ├── cashout.py
│   ├── Dockerfile
│   └── requirements.txt
├── producer/
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── docker-compose.yml
├── .gitignore
└── README.md
```

## Setup and Execution

The pipeline requires Docker and Docker Compose. Authentication credentials are supplied through shell environment variables rather than stored in the repository.

Required environment variables:

- `WS_TOKEN`: Authentication token for the transaction stream.
- `NVIDIA_API_KEY`: API key for the enabled LLM note parser.

To build and start the pipeline:

```bash
docker compose up --build
```

The WebSocket endpoint is configured through `WS_ENDPOINT` in `docker-compose.yml`.

To stop the pipeline and reset local state between completed practice rounds:

```bash
docker compose down -v
```

## Fraud Detection

### Pattern 1: Impossible Travel

In-person transactions are grouped by card ID and stored in Redis sorted sets using event time. Redis GEO commands calculate the distance between consecutive transactions. Transactions requiring travel at speeds greater than 900 km/h are flagged as potential fraud.

Cardholder notes are used to identify legitimate explanations for geographically distant purchases. Alerts within two simulated hours of an existing alert for the same card are suppressed to avoid reporting the same incident multiple times.

### Pattern 2: Card Testing

Transactions below $2.00 are stored in Redis sorted sets by card ID. A sliding 10-minute window identifies cards with five or more qualifying transactions.

The detector reports the event time of the fifth transaction and suppresses additional alerts within 10 simulated minutes of a previously reported incident.

Both online and in-person transactions are considered.

### Pattern 3: Test Then Cash-Out

The cash-out detector identifies purchases of at least $500 in the electronics or gift card categories that follow one or two purchases below $2.00 within a 15-minute window.

This detector shares the tiny-transaction history maintained by the card-testing detector. Potential cash-outs are initially held for five real seconds to allow late-arriving probes to enter the transaction history. Unmatched purchases are reconsidered when additional probes arrive and receive a final evaluation at EOS.

## Redis State Management

Redis maintains transaction history, geographic information, parsed cardholder notes, and duplicate suppression state.

| Key | Purpose |
|---|---|
| `seen:{txn_id}` | Transaction deduplication |
| `travel:{card_id}` | In-person transaction history |
| `geo:{card_id}` | Geographic transaction locations |
| `notes:{card_id}` | Parsed cardholder notes |
| `note_pending:{card_id}` | Notes awaiting processing |
| `alerts:{card_id}` | Impossible travel alert suppression |
| `tiny:{card_id}` | Transactions below $2.00 |
| `testing_alerts:{card_id}` | Card-testing alert suppression |

Transaction deduplication keys expire after 10 real minutes. Transaction histories and alert suppression keys use 30-minute TTLs. Sorted transaction histories are additionally trimmed to retain 12 simulated hours of relevant transactions.

Pending cash-out candidates are temporarily maintained in memory and cleared by the end of the round.

## Late-Arriving Events and Deduplication

All fraud detection windows are based on transaction event time rather than message arrival time. Redis sorted sets maintain transactions in chronological order, allowing detectors to identify patterns even when transactions arrive out of order.

Duplicate transactions are removed before being passed to the individual fraud detectors using Redis `SET NX` operations.

## End-of-Stream Handling

When an EOS message is received, the consumer processes any remaining transactions, resolves held impossible travel suspects, and evaluates pending cash-out candidates.

An EOS marker is then published to the `fraud-alerts` topic after all remaining alerts. The alert sender processes the remaining alerts before submitting the final event count to the grading server.

## LLM Integration

The pipeline uses NVIDIA's `nvidia/nemotron-3.5-super-vl-120b-a12b` model to interpret unstructured cardholder travel notes. The note parser runs independently of the transaction detector using a separate Kafka consumer group.

The model extracts travel destinations and date ranges, which are stored in Redis and used to distinguish legitimate travel from potentially fraudulent transactions. A potential impossible travel alert may be held for up to 10 seconds while a relevant cardholder note is being processed.

The NVIDIA API key is supplied through an environment variable and is not stored in the repository.

## Monitoring

The consumer reports running totals every 10 seconds, including:

- Messages and transactions received
- Duplicate transactions removed
- Impossible travel suspects
- Suppressed and excused alerts
- Card-testing alerts
- Test then cash-out alerts
- Total alerts written

## Known Limitations

- Impossible travel detection depends on the accuracy and availability of parsed cardholder notes.
- Late-arriving transactions may change the interpretation of an incident after an alert has already been submitted.
- Unmatched cash-out candidates remain in memory until EOS.
- Alert suppression windows may combine separate incidents occurring close together.
- Merchant burst detection is not implemented because only one optional fraud pattern contributes toward extra credit.

## Production Results

The final graded production run was completed on December 9, 2026, under the required resource constraints of 2 CPUs and 4 GiB of memory.

**Round ID:** `prod-20261209T200000Z`

| Metric | Result |
|---|---:|
| Total expected events (EOS) | 201,071 |
| Events received | 201,071 |
| Event capture rate | 100% |
| Failed Kafka deliveries | 0 |
| Duplicate swipes filtered | 984 |
| Impossible travel alerts | 96 |
| Card testing alerts | 113 |
| Test-then-cashout alerts | 104 |
| Merchant burst alerts | 0 |
| Total alerts accepted | 313 |
| Alerts dropped | 0 |
| Submission time after EOS | 5.0 seconds |
| On-time submission | Yes |

All 313 generated alerts were successfully accepted by the grader. The final submission returned HTTP status 200 and was received within the required 60-second window.

Production precision, recall, and F1 scores were not disclosed by the grader. However, the final practice round achieved precision, recall, and F1 scores of 1.00 for all three implemented fraud patterns.

Production logs and the final submission response are included in the `logs/` directory for reproducibility and verification.
