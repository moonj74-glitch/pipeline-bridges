"""A Word reply is read as it stands: a moved passage and a text box once, words kept apart, hyphens kept."""
import zipfile

from dispatch_desk.desk import text_of

W = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
     'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"')


def reply(tmp_path, body):
    path = tmp_path / 'reply.docx'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('word/document.xml', f'<w:document {W}><w:body>{body}</w:body></w:document>')
    return text_of(path)


def run(text):
    return f'<w:r><w:t>{text}</w:t></w:r>'


def test_a_moved_passage_and_a_text_box_are_read_once(tmp_path):
    box = f'<w:txbxContent><w:p>{run("Boxed.")}</w:p></w:txbxContent>'
    text = reply(tmp_path, f'<w:p><w:moveFrom>{run("Moved.")}</w:moveFrom>{run("First.")}</w:p><w:p><w:moveTo>{run("Moved.")}'
                 f'</w:moveTo><w:r><mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback>'
                 f'</mc:AlternateContent></w:r><w:ins>{run(" Added.")}</w:ins></w:p>')
    assert text == 'First.\nMoved. Added.\nBoxed.'


def test_words_stay_apart_and_hyphens_stay(tmp_path):
    text = reply(tmp_path, '<w:p><w:pPr><w:tabs><w:tab w:val="left"/></w:tabs></w:pPr><w:r><w:t>C1</w:t><w:tab/><w:t>done</w:t>'
                 '<w:br/><w:t>twenty</w:t><w:noBreakHyphen/><w:t>one</w:t></w:r></w:p>')
    assert text == 'C1\tdone\ntwenty-one'
