from tests.support import StudioTests, example


class ProgrammeTests(StudioTests):
    def test_v1_frozen_sheet_and_cue_progress(self):
        sheet = example('sheet.json')
        sheet['cues'].append({'cue_id': 'C', 'text': '读末节'})
        opened = self.open_studio(sheet=sheet)
        self.assertEqual((opened['sheet_id'], opened['open_position']), ('S', 0))
        self.reject(self.b, '/cue', 'cue_unopened', 409, round_id='R', cue_id='B')
        expected = {'cue_id': 'A', 'position': 0, 'text': '请翻页'}
        self.assertEqual(self.b('/cue', round_id='R', cue_id='A'), expected)
        original = self.b('/load', **sheet)
        reordered = dict(sheet, cues=list(reversed(sheet['cues'])))
        self.reject(self.b, '/load', 'sheet_conflict', 409, **reordered)
        self.assertEqual(self.b('/cue', round_id='R', cue_id='A'), expected)
        self.reject(self.b, '/cue', 'cue_unopened', 409, round_id='R', cue_id='C')
        self.assertEqual(self.b('/cue', round_id='R', cue_id='B')['position'], 1)
        self.reopen()
        self.assertEqual(self.b('/load', **sheet), original)
        self.assertEqual(self.b('/cue', round_id='R', cue_id='A'), expected)
        self.assertEqual(self.b('/cue', round_id='R', cue_id='C')['position'], 2)
        self.reject(self.b, '/cue', 'unknown_cue', 404, round_id='R', cue_id='foreign')

    def test_v2_unknown_sheet_leaves_no_round(self):
        self.reject(self.b, '/open', 'unknown_sheet', 404, round_id='R', sheet_id='missing')
        self.reject(self.b, '/round', 'unknown_round', 404, round_id='R')
        self.reject(self.b, '/cue', 'unknown_round', 404, round_id='R', cue_id='A')
        opened = self.open_studio()
        self.assertEqual((opened['round_id'], opened['sheet_id'], opened['revision']), ('R', 'S', 0))
        self.assertEqual(self.b('/cue', round_id='R', cue_id='A')['position'], 0)
