using Microsoft.EntityFrameworkCore;

namespace Keeper.Infrastructure.Persistence;

public sealed class KeeperDbContext(DbContextOptions<KeeperDbContext> options) : DbContext(options)
{
    public DbSet<ProposalEntity> Proposals => Set<ProposalEntity>();
    public DbSet<UserBriefingStateEntity> UserBriefingStates => Set<UserBriefingStateEntity>();
    public DbSet<WatchedItemEntity> WatchedItems => Set<WatchedItemEntity>();
    public DbSet<ReminderEntity> Reminders => Set<ReminderEntity>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<ProposalEntity>(e =>
        {
            e.ToTable("proposals");
            e.HasKey(x => x.Id);
            e.Property(x => x.Status).IsRequired();
            e.Property(x => x.SourceChannel).IsRequired();
            e.Property(x => x.RawTranscript).IsRequired();
            e.Property(x => x.ExtractionJson).IsRequired();
            e.Property(x => x.ReviewJson).IsRequired();
            e.Property(x => x.CreatedAt).IsRequired();
            e.Property(x => x.UpdatedAt).IsRequired();
            e.HasIndex(x => x.Status);
        });

        modelBuilder.Entity<UserBriefingStateEntity>(e =>
        {
            e.ToTable("user_briefing_state");
            e.HasKey(x => x.UserId);
            e.Property(x => x.UpdatedAt).IsRequired();
        });

        modelBuilder.Entity<WatchedItemEntity>(e =>
        {
            e.ToTable("watched_items");
            e.HasKey(x => new { x.UserId, x.ActionItemId });
            e.Property(x => x.CreatedAt).IsRequired();
            e.Property(x => x.UpdatedAt).IsRequired();
        });

        modelBuilder.Entity<ReminderEntity>(e =>
        {
            e.ToTable("reminders");
            e.HasKey(x => x.Id);
            e.Property(x => x.UserId).IsRequired();
            e.Property(x => x.ActionItemId).IsRequired();
            e.Property(x => x.RemindOn).IsRequired();
            e.Property(x => x.Status).IsRequired();
            e.Property(x => x.CreatedAt).IsRequired();
            e.Property(x => x.UpdatedAt).IsRequired();
            e.HasIndex(x => new { x.UserId, x.Status });
        });
    }
}
