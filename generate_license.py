#!/usr/bin/env python3
"""
Taikry-Movies VIP License Key Generator (Admin Tool).
Use this script to generate activation keys for your customers on Telegram.

Usage:
  python generate_license.py --hwid TK-XXXX-XXXX-XXXX --days 30
  python generate_license.py --hwid TK-XXXX-XXXX-XXXX --lifetime
  python generate_license.py (Interactive prompt mode)
"""

import sys
import argparse
from license_service import generate_key, get_hwid

def main():
    parser = argparse.ArgumentParser(description="Generate Taikry-Movies VIP License Key")
    parser.add_argument("--hwid", help="Customer's Hardware ID (e.g. TK-0665-6CE8-8D0F)")
    parser.add_argument("--days", type=int, default=30, help="License validity in days (default: 30)")
    parser.add_argument("--tier", default="VIP", help="License tier: VIP or PRO (default: VIP)")
    parser.add_argument("--lifetime", action="store_true", help="Generate permanent lifetime key")

    args = parser.parse_args()

    hwid = args.hwid
    if not hwid:
        print("=" * 65)
        print("  🔑 Taikry-Movies VIP License Key Generator (Admin Tool)")
        print("=" * 65)
        my_hwid = get_hwid()
        print(f"[*] Current Machine HWID: {my_hwid}")
        print()
        hwid = input("Enter Customer HWID (or press Enter to use current machine): ").strip()
        if not hwid:
            hwid = my_hwid

        days_in = input("Enter validity in days (e.g. 30, 90, 365, or 'lifetime'): ").strip()
        if days_in.lower() in ("lifetime", "perm", "permanent", "0"):
            days = 0
            is_lifetime = True
        else:
            try:
                days = int(days_in) if days_in else 30
                is_lifetime = False
            except ValueError:
                days = 30
                is_lifetime = False

        tier = input("Enter Tier [VIP / PRO] (default: VIP): ").strip().upper() or "VIP"
    else:
        days = 0 if args.lifetime else args.days
        tier = args.tier.upper()
        is_lifetime = args.lifetime

    key = generate_key(hwid=hwid, days=days, tier=tier)

    print("\n" + "=" * 65)
    print("  🎉 LICENSE KEY GENERATED SUCCESSFULLY!")
    print("=" * 65)
    print(f"  Target HWID : {hwid}")
    print(f"  Tier        : {tier}")
    print(f"  Duration    : {'LIFETIME (Permanent)' if (days <= 0 or is_lifetime) else f'{days} Days'}")
    print("-" * 65)
    print(f"  Activation Key : {key}")
    print("-" * 65)
    print("👉 Copy this key and send it to your customer on Telegram!\n")

if __name__ == "__main__":
    main()
