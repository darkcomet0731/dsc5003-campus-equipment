# Browser workflows

Follow the root README to seed PostgreSQL and start the FastAPI server. The same server provides the browser client and the JSON API. Use the synthetic student and administrator accounts listed in the README.

## Student

1. Sign in and open **Equipment**. Choose a type and enter part of a location. **Browse inventory** applies those filters, and **Check availability** adds the selected Shanghai time window.
2. Choose **Details** to see the asset, category, status and occupied intervals in the selected window. The catalog lists physical units by asset code.
3. Reserve an available unit with a future start time. The confirmation gives the reservation number, window and status. If a concurrent booking wins, the page displays the API conflict and refreshes the catalog and any open details dialog.
4. Open **My reservations** and select a status. The table shows planned times and actual pickup and return times when available. Cancel an eligible reservation from the same table.

## Administrator

1. In **Equipment management**, choose **Equipment types** to add or edit a model under an existing category. Choose **Physical units** to register an asset or update its type, asset code or location.
2. On an active unit with no outstanding commitment, select **Start maintenance** and provide a reason. Reload the browser and reopen **Equipment management**. Select **End maintenance**, review the recorded reason and start time, then confirm. The unit returns to Active.
3. Select **Retire** for an active unit that is ready to leave inventory. The API keeps its history and rejects retirement or maintenance while a live reservation or a loan is still open.
4. In **Lending desk**, use the status filter, check out an eligible reservation during its window, and record the return. Open **Statistics** for month-by-month demand, popular types and current overdue loans.

The browser renders confirmed API responses. It guards the active submit control against repeated clicks, shows field-level validation where the API identifies a form field, and returns an expired session to sign-in. A missing equipment detail can be dismissed to return to the catalog.

## Request paths

| Browser action | API and state change |
| --- | --- |
| Filter and inspect equipment | `GET /units` and `GET /units/{id}/availability` apply the same booking overlap rule. |
| Reserve, cancel, check out or return | The reservation and loan routes validate the signed-in role, lock the physical unit and commit the operation before the browser refreshes the records. |
| Choose a category for a type | `GET /admin/equipment-categories` lists existing categories for administrator forms. |
| Start and end maintenance | The start route creates an open record. `GET /admin/units/{id}/maintenance/current` locates it after a reload. The close route records the end time and restores the active status. |
| Refresh dashboard | The administrator statistics routes return monthly bookings, popular types and the current overdue list. |

## Validation and screenshots

- [Equipment management](ui-screenshots/administrator-equipment.png) and [ending maintenance after reload](ui-screenshots/administrator-maintenance.png)
- [Student equipment details](ui-screenshots/student-equipment-details.png) and [availability refresh after a competing booking](ui-screenshots/student-reservation-conflict.png)
- [Browser acceptance record](../results/c-browser-smoke.json) and [PostgreSQL integration suite](../results/pytest-c.xml)
