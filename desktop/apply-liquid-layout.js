// Add the reference cards to the active Plasma desktop. Existing panels,
// wallpaper, extra monitors and unrelated widgets stay where they are.
const desktop = desktopForScreen(0);
const display = screenGeometry(0);
const plugin = "org.taskfern.liquidtile";
const top = panels().find(panel => panel.screen === 0 && panel.location === "top");
const bottom = panels().find(panel => panel.screen === 0 && panel.location === "bottom");
if (top && top.widgets("local.top.status").length)
    top.height = Math.round(48 * display.width / 1672);
if (bottom && bottom.widgets("com.github.mattanis.macosdock").length)
    bottom.height = Math.round(64 * display.width / 1672);
const topInset = top ? top.height + Math.round(14 * display.width / 1672) : 0;
const tiles = [
    ["clock", 31, 103, 359, 159],
    ["weather", 31, 280, 359, 139],
    ["system", 31, 437, 359, 142],
    ["network", 31, 597, 359, 142],
    ["media", 1263, 103, 385, 166],
    ["schedule", 1263, 295, 385, 162],
    ["terminal", 1263, 482, 385, 180],
];
for (const [kind, x, y, width, height] of tiles) {
    let widget = desktop.widgets(plugin).find(item => {
        item.currentConfigGroup = ["General"];
        return item.readConfig("kind") === kind;
    });
    const box = [x * display.width / 1672, Math.max(0, y * display.height / 941 - topInset),
                 width * display.width / 1672, height * display.height / 941].map(Math.round);
    if (!widget) {
        widget = desktop.addWidget(plugin, ...box);
        widget.currentConfigGroup = ["General"];
        widget.writeConfig("kind", kind);
    }
    widget.geometry = new QRectF(...box);
    widget.reloadConfig();
}
