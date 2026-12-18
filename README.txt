BABAKMED - OFFLINE LOCAL NETWORK STARTER
=========================================

REQUIREMENTS
- Windows computer
- Python 3.10 or newer
- Visual Studio Code

FIRST-TIME SETUP
1. Extract this ZIP.
2. Open the project folder in VS Code.
3. Open Terminal > New Terminal.
4. (Recommended) Create a virtual environment:
      py -m venv .venv
      .venv\Scripts\activate
5. Install Flask:
      py -m pip install -r requirements.txt
6. Start the application:
      py app.py
7. On the main computer, open:
      http://127.0.0.1:5000
8. Create the first administrator account when prompted.

WINDOWS DESKTOP ICON
This starter project does not include a desktop launcher. Start it with `py app.py`
from the project folder and keep the server window open while using BabakMed.

ACCESS FROM OTHER DEVICES ON THE SAME WI-FI
1. Keep the main computer running and connected to the local Wi-Fi.
2. Find its local IPv4 address by running `ipconfig` in Command Prompt.
3. On another device connected to the same Wi-Fi, open:
      http://MAIN-COMPUTER-IP:5000
   Example only: http://192.168.1.100:5000
4. If Windows Firewall asks, allow Python on PRIVATE networks only.

IMPORTANT
- This is an educational prototype, not yet approved for real clinical operations.
- Use sample data while developing. Have the health center verify medicine names,
  strengths, units, and stock counts before any real use.
- Back up BabakMed.db regularly. Do not delete it; it contains the inventory.
- Close any running server before the first startup of this version. An existing
  medistock.db is renamed to BabakMed.db. If BabakMed.db already exists, it is
  used without replacing either database.
- Keep the server computer physically secure and use a trusted private network.
- Change the Flask SECRET_KEY before deployment and add HTTPS / stronger security
  before handling real operational data.
- The app currently gives staff read-only access and admins inventory editing access.
- Users can change their username or password from My account. Admins can view account names and roles and reset other users' passwords from Users.
- Internet is not needed on the local network, but other devices must be connected
  to the same Wi-Fi/LAN to share the central database.

UPDATED INVENTORY FIELDS
- Medication category choices match the labels photographed at the small pharmacy:
  Anti-asthma, Analgesic/Antipyretic, TB Meds, Analgesic, Pain Reliever, NSAID
  (Non-Steroidal Anti-Inflammatory Drug), Anticholinergic, Antidiarrheal,
  Gastrokinetic, Mucolytics/Cough, Vitamins, Mucolytics, Multivitamins, Antacid,
  Diuretics, and Other
- Generic name shown first, with brand name directly underneath
- Dosage form and dosage strength shown as separate fields
- Optional expiry date; medicines past their expiry date are marked Expired in
  the inventory and stock reports, alongside their stock-level status
- Search matches generic name, brand, category, strength, and dosage form
- The sidebar shows the local date and time

REPORTS
- Use the dashboard quick-access cards for the current stock report, audit history,
  and shortage list.
- The shortage list includes medicines at or below their reorder level, including
  out-of-stock medicines.
- Audit history displays the latest 200 recorded stock changes.
