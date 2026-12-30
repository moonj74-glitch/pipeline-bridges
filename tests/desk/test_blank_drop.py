from dispatch_desk.packet import read_drop


def test_blank_body_does_not_make_headers_the_prompt():
    drop = read_drop("Title: Demo\nReviewers: GPT\n--- PROMPT ---\n  \n", "tmp")
    assert drop["prompt"] == ""
