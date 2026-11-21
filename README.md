# SerbisyoQ

> **Disclaimer:** SerbisyoQ is an academic prototype developed as a Data Structures and Algorithms (DSA) final project. It is not an official system of any LGU or PESO office and is designed to demonstrate selected PESO services, not to represent or support every PESO service.

**SerbisyoQ** is a queue management system concept for selected services offered by the Public Employment Service Office (PESO). It is intended to organize service requests, make queue progress easier to follow, and help PESO staff manage transactions and records.

## Project goals

PESO offices connect jobseekers with employers through services such as job matching, career coaching, and labor market information. During busy periods, manual queues can make it difficult to keep service orderly, communicate wait progress, collect complete information, and review transaction activity.

As a Data Structures and Algorithms (DSA) final project, SerbisyoQ also demonstrates the use of stacks, queues, trees, graphs, arrays, and lists in a practical service queue scenario. It aims to provide a digital intake and queue workflow for selected PESO services, alongside tools for jobseekers, employers, PESO staff, and administrators.

## Intended users

- **Jobseekers and employers** submit service requests, review requirements, receive a queue number, and monitor queue progress.
- **PESO staff** manage incoming requests, call the next applicant, and update transaction statuses.
- **PESO administrators and LGUs** review transaction activity and use reports to understand service demand and busy periods.

## Planned features

- **Digital service requests:** Access a public portal, choose a PESO program or service, review its required documents, and submit information.
- **Categorized queue numbers:** Generate a queue number for each successfully submitted request (for example, `P-001` for a job placement queue).
- **Staff dashboard:** View requests, call the next eligible applicant, manage the queue, and update statuses such as `For Assessment` or `Referred`.
- **Public queue monitor:** Show current and upcoming queue numbers, service counters, and announcements.
- **Transaction records and reports:** Store request and status history and summarize transaction volumes, waiting times, and peak service hours.
- **QR access:** Let applicants open the service portal by scanning a QR code.

## Typical workflow

1. An applicant opens the portal and selects a PESO service.
2. They review the service requirements, enter their information, and submit a request.
3. The system saves the request and returns a categorized queue number.
4. Staff manage the waiting queue and update the transaction as service progresses.
5. The public monitor displays queue progress; completed transactions remain available for reporting and review.

## Proposed technology

- **Language:** Python
- **Web interface:** A Python web framework (framework selection is to be confirmed)
- **Database:** SQLite

The implementation should be treated as a prototype until the framework, deployment approach, access controls, and data protection requirements are defined. Do not enter real applicant personal information into a development deployment.

## DSA project requirements

The project is required to use the following data structure techniques. Their final roles should match the implementation:

- **Stack:** Manage last-in, first-out actions where appropriate, such as a history of recent administrative actions.
- **Queue:** Manage applicants in first-in, first-out service order.
- **Trees:** Organize or search service or transaction records.
- **Graph:** Represent the flow between selected services or service steps.
- **Array:** Store fixed-size or indexed data used by the application.
- **List:** Hold collections of requests or queue entries for processing and display.

These describe the project's DSA requirements and intended use cases; they should be updated to reflect the final implementation.

## Project status

This README describes the intended system based on the project brief. Setup and run instructions will be added once the application framework and current implementation are available.

## Project Development Team

- Ferrer, Angelo Terrence D.
- Flores, Prince Menard T.
- Guillen, Rod John F.
- Mayor, John Luis V.
- Pagdanganan, Kryzle Camille S.
