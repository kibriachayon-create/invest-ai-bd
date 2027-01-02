"""Tests for resilient official macro HTML table parsing."""
import unittest

from macro_data import parse_html_tables, _select_relevant_table


class MacroDataParsingTests(unittest.TestCase):
    def test_selects_inflation_table_from_page_tables(self):
        html = """
        <html><body>
        <table><tr><th>Menu</th></tr><tr><td>Home</td></tr></table>
        <table>
          <tr><th>Rate of Inflation</th><th>Nov 2026</th></tr>
          <tr><td>Point to point</td><td>7.97%</td></tr>
          <tr><td>Monthly Average</td><td>8.63%</td></tr>
        </table>
        </body></html>
        """
        tables = parse_html_tables(html)
        selected = _select_relevant_table(tables, ("point to point", "monthly average"))
        self.assertIsNotNone(selected)
        self.assertIn("Point to point", selected.astype(str).to_string())

    def test_empty_html_returns_no_tables(self):
        self.assertEqual(parse_html_tables("<html><body>No data</body></html>"), [])


if __name__ == "__main__":
    unittest.main()
