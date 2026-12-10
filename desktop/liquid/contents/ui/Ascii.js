.pragma library

function weather(icon, tick) {
    const cloud = [
        "        .--.  .-.",
        "    .--'    `'   `-.",
        "  .'    .--.   .-.  `.",
        " (____.'    `-'   `.__)"
    ]
    if (!icon)
        return ["", "    . . .", "      . ."]
    if (icon.indexOf("clear") >= 0)
        return tick % 2 ? ["  `    |    '", "    .-'''-.", " --(       )--", "    `-...-'", "  '    |    `"]
                        : ["   \\   |   /", "    .-'''-.", " --(   +   )--", "    `-...-'", "   /   |   \\"]
    if (icon.indexOf("fog") >= 0)
        return cloud.concat(["  ~~~~   ~~~~~   ~~~", "     ~~~~~   ~~~~~"])
    if (icon.indexOf("snow") >= 0)
        return cloud.concat(tick % 2 ? ["   .    *    .   *", "     *    .    *"] : ["     *    .    *", "   .    *    .   *"])
    if (icon.indexOf("storm") >= 0)
        return cloud.concat(tick % 5 === 0 ? ["     /   _/   /", "        /_  /", "         /"] : ["    /   /   /", "  /   /   /"])
    if (/showers|rain/.test(icon))
        return cloud.concat(tick % 2 ? ["    /   /  _/  /", "  /   /    / /"] : ["  /   /   /   /", "    /   /   /"])
    return cloud.map(line => " ".repeat(tick % 8 < 4 ? 1 : 0) + line)
}

function penguin(frame) {
    const eyes = frame % 12 === 10 ? "-.   .-" : "o.   .o"
    const scarf = ["::--..", "::---.", "::--~."][frame % 3]
    return [
        "           _..---.._",
        "        .-'  .---.  '-.",
        "       /    (" + eyes + ")    \\",
        "      |       .-v-.       |",
        "      |      /_===_\\      |",
        "      /\\      `---'      /\\",
        "  _.-'  `-. .:::::. .-'  '-._",
        " /  .--.   |" + scarf + "|   .--.  \\",
        " \\_/    \\  | .:::. |  /    \\_/",
        "          \\ | : : | /",
        "           \\`.___.'/",
        "           /       \\",
        "       ___/  /\\ /\\  \\___",
        "      `----''     ''----'"
    ].join("\n")
}

function traffic(samples, columns, rows, beat) {
    const grid = Array.from({length: rows}, () => Array(columns).fill(" "))
    const middle = Math.floor(rows / 2)
    grid[middle].fill("·")
    let peak = 1
    for (const pair of samples)
        peak = Math.max(peak, pair[0], pair[1])
    const visible = samples.slice(-columns)
    for (let i = 0; i < visible.length; i++) {
        const x = columns - visible.length + i
        for (let lane = 0; lane < 2; lane++) {
            const value = visible[i][lane]
            if (value <= 0)
                continue
            const height = Math.max(1, Math.round(Math.sqrt(value / peak) * (middle - 1)))
            const direction = lane ? 1 : -1
            for (let step = 1; step <= height; step++) {
                const y = middle + step * direction
                grid[y][x] = step === height ? (lane ? "v" : "^") : ((x + step + beat) % 4 === 0 ? ":" : ".")
            }
        }
    }
    return grid.map(row => row.join(""))
}
