"""lib/staffwords.py: the sentences that many of the app's messages end with, so that library staff read each of them in one form. PERSISTS follows a
step that staff can try; REPORT stands where there is none. CHARGES says where to find what was charged when the app doesn't know it. ADD_CREDIT comes
before a new estimate when the credit is too low (panel.js and batch.js have the same words). PAID_AGAIN stands beside "start a new run".
"""

PERSISTS = "If the problem persists, report the issue to the app's developers."
REPORT = "Report the issue to the app's developers."
CHARGES = "The exact charges are listed on the AI service's activity page."
ADD_CREDIT = 'Credit must be added to the AI service account.'
PAID_AGAIN = 'A new run is charged again if it uses the AI.'
