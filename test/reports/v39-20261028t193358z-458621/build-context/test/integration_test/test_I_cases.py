"""Selected integration test scenarios.

The actual setup, test methods and assertions are in test/backend/.
Open test/TEST_SOURCE_INDEX.md for direct case-to-method links.
The selection runner reuses those checks without duplicating assertions.
"""
from test.helpers.selection import selected_class

SelectedCases = selected_class('integration_test')
