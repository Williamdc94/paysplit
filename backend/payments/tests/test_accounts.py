import pytest

from payments.accounts import best_account_name, save_wallet_data


@pytest.mark.parametrize("bank, full, expected", [
    ("Joh", "John Adamu", "John Adamu"),                   # Monnify sandbox truncation
    ("", "John Adamu", "John Adamu"),
    (None, "John Adamu", "John Adamu"),
    ("PaySplit/John Adamu", "John Adamu", "PaySplit/John Adamu"),  # a real, different name is kept
    ("John Adamu", "John Adamu", "John Adamu"),
    ("Joh", "", "Joh"),
    ("Mary", "John Adamu", "Mary"),
])
def test_best_account_name(bank, full, expected):
    assert best_account_name(bank, full) == expected


class _Account:
    hepaid_wallet_id = status = currency = bank_name = bank_code = account_number = account_name = ""
    other_accounts = []
    saved = False

    def save(self):
        self.saved = True


def test_save_wallet_data_uses_full_name_for_every_bank_account():
    data = {"id": "w1", "status": "Active", "currency": "NGN", "fundingAccount": {
        "accountName": "John Adamu",
        "accounts": [
            {"bankCode": "035", "bankName": "Wema bank", "accountNumber": "3312244124", "accountName": "Joh"},
            {"bankCode": "232", "bankName": "Sterling bank", "accountNumber": "2004635371", "accountName": "Joh"},
        ]}}
    account = _Account()
    save_wallet_data(account, data)
    assert account.saved
    assert (account.bank_name, account.account_number, account.account_name) == ("Wema bank", "3312244124", "John Adamu")
    assert account.other_accounts[0]["accountName"] == "John Adamu"
