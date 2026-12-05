<script>
	import IconButton from '@smui/icon-button';

    export let year, displayWeek, selected, length, type = 'regular';

    const TYPE_LABEL = { playoff: 'Playoffs', placement: 'Placement game' };

    const nav = (dir) => {
        if(dir === "left") {
            if(selected > 0) {
                selected--;
            } else {
                selected = length - 1;
            }
        } else {
            if(selected < length - 1) {
                selected++;
            } else {
                selected = 0;
            }
        }
    }
</script>

<style>
    .container {
        display: flex;
        justify-content: center;
        align-items: center;
    }
    h4 {
        display: inline-block;
        text-align: center;
        font-size: 1.6em;
        margin: 10px 20px;
    }
</style>

<div class="container">
    {#if length > 0}
        <IconButton class="material-icons" onclick={() => nav("left")}>chevron_left</IconButton>
    {/if}
    <h4>{year} Week {displayWeek}{TYPE_LABEL[type] ? ` · ${TYPE_LABEL[type]}` : ''}</h4>
    {#if length > 0}
        <IconButton class="material-icons" onclick={() => nav("right")}>chevron_right</IconButton>
    {/if}
</div>