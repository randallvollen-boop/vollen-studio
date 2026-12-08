"""The agent's help in the page: the guide is read, the screen is not.

The loop of the panel is driven with the harness of the agent loop, so
the same fake screen, the same fake server and the same wait for the
run to settle are used.
"""

from __future__ import annotations

from test_agent_loop_js import FIND, run_node


def test_find_help_is_dispatched_and_preserved_without_touching_a_screen() -> None:
    run_node(
        FIND
        + """
        let navigations = 0;
        const realGet = api.get;
        api.get = async (path) => {
          if (path === '/api/agent/help?question=where%20is%20watercolour') {
            return {
              matches: [{
                page: 'photo-tools',
                heading: 'Change the style',
                url: '/guide/photo-tools#change-the-style',
                paragraph: 'Use Change the style on Photo edits.'
              }],
              where_is: {
                'photo edit': '#photo-edits',
                gallery: 'Open Gallery in the main dock.'
              }
            };
          }
          return realGet(path);
        };
        window.StudioMac.router.go = () => { navigations += 1; };

        script = [
          {text: '', tool_calls: [{
            id: 'help-1',
            name: 'find_help',
            arguments: {question: 'where is watercolour'},
            error: ''
          }]},
          {text: 'Use Change the style on Photo edits.', tool_calls: []}
        ];

        await say('where is watercolour');

        assert.equal(navigations, 0, 'reading help does not navigate');
        assert.equal(screen.words, '', 'reading help does not change controls');
        assert.equal(screen.inputs.length, 0, 'reading help does not pick inputs');
        assert.equal(turns.length, 2);

        const history = turns[1].messages;
        const assistant = history.filter((item) =>
          item.role === 'assistant' && item.tool_calls
        ).slice(-1)[0];
        const tool = history.filter((item) =>
          item.role === 'tool' && item.tool_call_id === 'help-1'
        ).slice(-1)[0];

        assert.equal(
          assistant.tool_calls[0].arguments.question,
          'where is watercolour'
        );

        const result = JSON.parse(tool.content);
        assert.equal(
          result.state.matches[0].url,
          '/guide/photo-tools#change-the-style'
        );
        assert.equal(
          result.state.matches[0].paragraph,
          'Use Change the style on Photo edits.'
        );
        assert.equal(result.state.where_is['photo edit'], '#photo-edits');
        assert.equal(
          result.state.where_is.gallery,
          'Open Gallery in the main dock.'
        );
        assert.ok(
          texts(panelNode).includes('Use Change the style on Photo edits.')
        );
        """
    )


def test_help_on_a_touched_screen_asks_for_no_work() -> None:
    """An answer is not work: the screen that is not ready is left alone."""

    run_node(
        FIND
        + """
        const realGet = api.get;
        api.get = async (path) => {
          if (path.startsWith('/api/agent/help?')) {
            return {matches: [], where_is: {'photo edit': '#photo-edits'}};
          }
          return realGet(path);
        };
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''}]},
          {text: 'What should change?', tool_calls: []},
          {text: '', tool_calls: [{id: 'h', name: 'find_help', arguments: {question: 'where is watercolour'}, error: ''}]},
          {text: 'Use Change the style on Photo edits.', tool_calls: []}
        ];
        await say('open photo edits');
        assert.ok(!texts(panelNode).some((t) => t.startsWith('Not ready yet:')));
        const before = turns.length;
        await say('where is watercolour');
        assert.ok(
          !texts(panelNode).some((t) => t.startsWith('Not ready yet:')),
          'an answer asks for no work'
        );
        assert.equal(screen.words, '', 'the screen is not changed');
        assert.equal(turns.length, before + 2, 'the question and the answer');
        // A later request asks for work again.
        script = [{text: 'Okay.', tool_calls: []}];
        await say('make it night');
        assert.ok(
          texts(panelNode).some((t) => t.startsWith('Not ready yet:')),
          'the notes come back with the next request'
        );
        """
    )


def test_help_on_settings_does_not_claim_a_change() -> None:
    run_node(
        FIND
        + """
        const realGet = api.get;
        api.get = async (path) => {
          if (path.startsWith('/api/agent/help?')) {
            return {matches: [], where_is: {'photo edit': '#photo-edits'}};
          }
          return realGet(path);
        };
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#settings'}, error: ''}]},
          {text: 'What would you like?', tool_calls: []},
          {text: '', tool_calls: [{id: 'h', name: 'find_help', arguments: {question: 'where is watercolour'}, error: ''}]},
          {text: 'The change is in Photo edits.', tool_calls: []}
        ];
        await say('open settings');
        await say('where is watercolour');
        assert.ok(
          texts(panelNode).includes('The change is in Photo edits.'),
          'the answer is shown'
        );
        assert.equal(turns.length, 4, 'no turn asks for a change');
        assert.equal(card(), null, 'Settings never gets a job card');
        """
    )


def test_help_survives_another_read_only_tool() -> None:
    run_node(
        FIND + """
        script = [
          {text: '', tool_calls: [{id: 'a', name: 'open_screen', arguments: {route: '#photo-edits'}, error: ''}]},
          {text: 'What should change?', tool_calls: []}
        ];
        await say('open photo edits');
        const before = turns.length;
        script = [
          {text: '', tool_calls: [
            {id: 'help', name: 'find_help', arguments: {question: 'job details'}, error: ''},
            {id: 'jobs', name: 'list_jobs', arguments: {}, error: ''}
          ]},
          {text: 'Check the reason in Job details.', tool_calls: []}
        ];
        await say('where can I see why a job failed');
        assert.equal(turns.length, before + 2);
        assert.ok(!texts(panelNode).some(t => t.startsWith('Not ready yet:')));
        assert.equal(screen.words, '');
        assert.equal(makes, 0);
        """
    )


def test_help_links_are_preserved_without_preserving_other_addresses() -> None:
    run_node(
        """
        api.get = async () => ({matches: [
          {page: 'photo-tools', heading: 'Style', url: '/guide/photo-tools#style', paragraph: 'Use style.'},
          {page: 'bad', heading: 'Bad', url: 'https://example.invalid/file', paragraph: 'https://example.invalid/picture'}
        ], where_is: {style: '#photo-edits'}});
        script = [
          {text: '', tool_calls: [{id: 'help', name: 'find_help', arguments: {question: 'style'}, error: ''}]},
          {text: 'Use style.', tool_calls: []}
        ];
        await say('where is style');
        const result = JSON.parse(turns[1].messages.find(m => m.role === 'tool').content);
        assert.equal(result.state.matches[0].url, '/guide/photo-tools#style');
        assert.equal(result.state.matches[1].url, '');
        assert.ok(!JSON.stringify(result).includes('example.invalid'));
        """
    )


def test_a_failing_help_is_told_to_the_model() -> None:
    run_node(
        FIND
        + """
        const realGet = api.get;
        api.get = async (path) => {
          if (path.startsWith('/api/agent/help?')) {
            const err = new Error('The guide could not be read.');
            err.status = 500;
            throw err;
          }
          return realGet(path);
        };
        script = [
          {text: '', tool_calls: [{id: 'h', name: 'find_help', arguments: {question: 'where is watercolour'}, error: ''}]},
          {text: 'I could not read the guide.', tool_calls: []}
        ];
        await say('where is watercolour');
        const tool = turns[1].messages.filter((m) => m.role === 'tool').slice(-1)[0];
        const result = JSON.parse(tool.content);
        assert.equal(result.ok, false);
        assert.ok(
          result.error.indexOf('could not be read') >= 0,
          'the model is told what went wrong: ' + result.error
        );
        assert.equal(screen.words, '', 'the screen is not changed');
        """
    )


def test_help_keeps_the_screen_alone_even_when_it_holds_something() -> None:
    """The screen is not read, so it is not asked what to keep or clear."""

    run_node(
        FIND
        + """
        const realGet = api.get;
        api.get = async (path) => {
          if (path.startsWith('/api/agent/help?')) {
            return {matches: [], where_is: {}};
          }
          return realGet(path);
        };
        mountScreen('#photo-edits');
        screen.words = 'a night sky';
        const asked = () => buttons.filter((b) => b.label === 'Keep' || b.label === 'Clear').length;
        const before = asked();
        script = [
          {text: '', tool_calls: [{id: 'h', name: 'find_help', arguments: {question: 'where is watercolour'}, error: ''}]},
          {text: 'Use Change the style on Photo edits.', tool_calls: []}
        ];
        await say('where is watercolour');
        assert.equal(asked(), before, 'nothing is asked');
        assert.equal(screen.words, 'a night sky', 'the screen is not changed');
        """
    )
