import urllib.request
import xml.etree.ElementTree as ET

URL = "https://www.moex.com/export/news.aspx?cat=100"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": (
        "application/rss+xml, "
        "application/xml, "
        "text/xml, */*"
    ),
}


def main():
    print("=" * 60)
    print("PROJECT ALPHA — MOEX RSS CONNECTION TEST")
    print("=" * 60)

    request = urllib.request.Request(
        URL,
        headers=HEADERS,
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=30,
        ) as response:

            content = response.read()

            print("HTTP STATUS:", response.status)
            print("CONTENT TYPE:", response.headers.get("Content-Type"))
            print("FINAL URL:", response.url)
            print("CONTENT SIZE:", len(content), "bytes")

        if not content:
            raise ValueError("Empty RSS response")

        root = ET.fromstring(content)

        items = [
            element
            for element in root.iter()
            if element.tag.split("}")[-1].lower()
            in {"item", "entry"}
        ]

        print("XML ROOT:", root.tag)
        print("NEWS ITEMS:", len(items))

        if items:
            for element in items[:3]:
                for child in element:
                    if child.tag.split("}")[-1].lower() == "title":
                        print("TITLE:", "".join(child.itertext()).strip())
                        break

        print()
        print("STATUS: MOEX RSS TEST PASSED")

    except Exception as error:
        print()
        print("STATUS: MOEX RSS TEST FAILED")
        print("ERROR TYPE:", type(error).__name__)
        print("ERROR:", error)

    print()
    print("No source files were modified.")
    print("No trading operations were performed.")
    print("=" * 60)


if __name__ == "__main__":
    main()